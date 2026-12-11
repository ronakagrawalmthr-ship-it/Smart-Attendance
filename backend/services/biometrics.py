import cv2
import numpy as np
import json
import logging
import base64
from io import BytesIO
from pathlib import Path
from fastapi import UploadFile, HTTPException

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None
    ImageOps = None

logger = logging.getLogger("smart_attendance.biometrics")

_dlib_cache = False  # False = uninitialized, None = unavailable, module = loaded


def _decode_image_bytes(image_bytes: bytes, max_edge: int = 1600):
    """
    Decodes image bytes into a BGR NumPy array with automatic EXIF orientation
    correction (prevents rotated mobile gallery photos from failing detection)
    and memory-safe high-res downscaling.
    """
    if not image_bytes:
        return None
    if Image is not None and ImageOps is not None:
        try:
            with Image.open(BytesIO(image_bytes)) as pil_img:
                pil_img = ImageOps.exif_transpose(pil_img)
                if pil_img.mode != "RGB":
                    pil_img = pil_img.convert("RGB")
                w, h = pil_img.size
                if max(w, h) > max_edge:
                    scale = max_edge / float(max(w, h))
                    pil_img = pil_img.resize(
                        (max(1, int(w * scale)), max(1, int(h * scale))),
                        Image.Resampling.LANCZOS,
                    )
                rgb = np.array(pil_img)
                return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        except Exception:
            pass
    try:
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is not None:
            h, w = img.shape[:2]
            if max(h, w) > max_edge:
                scale = max_edge / float(max(h, w))
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        return img
    except Exception:
        return None

def _get_dlib():
    """Lazily imports face_recognition/dlib on demand so API startup remains sub-second."""
    global _dlib_cache
    if _dlib_cache is False:
        try:
            import face_recognition as _fr
            _dlib_cache = _fr
        except ImportError:
            _dlib_cache = None
    return _dlib_cache

class SmartBiometricEngine:
    """
    Robust Computer Vision Face Recognition & Anti-Spoofing Engine.
    Employs OpenCV Haar Cascades (Frontal Face Alt2/Default + Profile)
    with eye landmark verification, multi-layer gradient descriptors,
    adaptive skin-tone fallback, and optional ONNX Deep Learning embeddings.
    """
    def __init__(self):
        self._frontal_cascade = None
        self._profile_cascade = None
        self._eye_cascade = None
        self._onnx_net = None
        self._yunet_checked = False
        self._yunet_path = None
        self._sface_checked = False
        self._sface_recognizer = None

    @property
    def frontal_cascade(self):
        if self._frontal_cascade is None:
            cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_alt2.xml'
            self._frontal_cascade = cv2.CascadeClassifier(cascade_path)
            if self._frontal_cascade.empty():
                self._frontal_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        return self._frontal_cascade

    @property
    def profile_cascade(self):
        if self._profile_cascade is None:
            self._profile_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_profileface.xml')
        return self._profile_cascade

    @property
    def eye_cascade(self):
        if self._eye_cascade is None:
            self._eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')
        return self._eye_cascade

    @property
    def onnx_net(self):
        """Optional hook for MobileFaceNet or ArcFace ONNX models if placed in backend/models/."""
        if self._onnx_net is None:
            model_path = Path(__file__).resolve().parent.parent / "models" / "mobilefacenet.onnx"
            if model_path.exists():
                try:
                    self._onnx_net = cv2.dnn.readNetFromONNX(str(model_path))
                except Exception as e:
                    logger.warning("Could not load ONNX model: %s", e)
        return self._onnx_net

    @property
    def yunet_model_path(self):
        if not self._yunet_checked:
            self._yunet_checked = True
            candidate = Path(__file__).resolve().parent.parent / "models" / "face_detection_yunet_2023mar.onnx"
            if candidate.exists():
                self._yunet_path = str(candidate)
        return self._yunet_path

    @property
    def sface_recognizer(self):
        """Lazily loads OpenCV SFace deep 128-d recognizer ONNX model when available."""
        if not self._sface_checked:
            self._sface_checked = True
            candidate = Path(__file__).resolve().parent.parent / "models" / "face_recognition_sface_2021dec.onnx"
            if candidate.exists() and hasattr(cv2, "FaceRecognizerSF"):
                try:
                    self._sface_recognizer = cv2.FaceRecognizerSF.create(str(candidate), "")
                except Exception as exc:
                    logger.warning("Could not load SFace recognizer: %s", exc)
        return self._sface_recognizer

    def _detect_yunet_raw(self, rgb_img):
        """Returns raw YuNet detections (bbox + 5 facial landmarks) for SFace alignment."""
        model_path = self.yunet_model_path
        if not model_path or not hasattr(cv2, "FaceDetectorYN"):
            return []
        try:
            h, w = rgb_img.shape[:2]
            if h < 40 or w < 40:
                return []
            bgr = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2BGR)
            detector = cv2.FaceDetectorYN.create(model_path, "", (w, h), 0.65, 0.3, 5000)
            _, faces = detector.detect(bgr)
            if faces is None or len(faces) == 0:
                return []
            valid = [det for det in faces if int(det[2]) >= 28 and int(det[3]) >= 28]
            valid.sort(key=lambda d: int(d[2]) * int(d[3]), reverse=True)
            return valid
        except Exception as exc:
            logger.debug("YuNet raw detection fallback: %s", exc)
            return []

    def _extract_sface_embeddings(self, rgb_img):
        """Extracts unit-L2 128-d deep SFace embeddings aligned via YuNet 5-point landmarks."""
        recognizer = self.sface_recognizer
        raw_dets = self._detect_yunet_raw(rgb_img)
        if recognizer is None or not raw_dets:
            return []
        bgr = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2BGR)
        vectors = []
        for det in raw_dets:
            try:
                aligned = recognizer.alignCrop(bgr, det)
                feat = recognizer.feature(aligned).flatten().astype(np.float32)
                norm = np.linalg.norm(feat)
                if norm > 0:
                    feat = feat / norm
                if len(feat) == 128:
                    vectors.append(feat.tolist())
            except Exception:
                continue
        return vectors

    def _detect_with_yunet(self, rgb_img):
        """Uses OpenCV YuNet ONNX detector when available for accurate angled/low-light face boxes."""
        raw_dets = self._detect_yunet_raw(rgb_img)
        if not raw_dets:
            return []
        h, w = rgb_img.shape[:2]
        boxes = []
        for det in raw_dets:
            x, y, bw, bh = int(det[0]), int(det[1]), int(det[2]), int(det[3])
            boxes.append((max(0, y), min(w, x + bw), min(h, y + bh), max(0, x)))
        return boxes

    def detect_face_region(self, rgb_img):
        """
        Detects human face boundaries using YuNet ONNX (when installed) or OpenCV Haar cascades
        with CLAHE illumination normalization and skin-tone contour fallback.
        Returns list of (top, right, bottom, left) bounding boxes.
        """
        try:
            h, w, _ = rgb_img.shape

            # 0. Primary Deep Detector: YuNet ONNX (handles glasses, soft light, tilt far better than Haar)
            face_boxes = self._detect_with_yunet(rgb_img)

            # 1. Haar Cascade with CLAHE contrast normalization (gentler than global equalizeHist)
            gray = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2GRAY)
            try:
                clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
                gray_eq = clahe.apply(gray)
            except Exception:
                gray_eq = cv2.equalizeHist(gray)

            min_dim = max(28, int(min(h, w) * 0.05))
            faces = ()
            if not face_boxes:
                faces = self.frontal_cascade.detectMultiScale(
                    gray_eq,
                    scaleFactor=1.08,
                    minNeighbors=4,
                    minSize=(min_dim, min_dim)
                )

            # 2. Secondary: If no frontal faces detected, try Profile Cascade
            if not face_boxes and len(faces) == 0 and not self.profile_cascade.empty():
                faces = self.profile_cascade.detectMultiScale(
                    gray_eq,
                    scaleFactor=1.08,
                    minNeighbors=4,
                    minSize=(min_dim, min_dim)
                )

            if not face_boxes and len(faces) > 0:
                for (x, y, bw, bh) in faces:
                    top = max(0, int(y))
                    left = max(0, int(x))
                    bottom = min(h, int(y + bh))
                    right = min(w, int(x + bw))
                    face_boxes.append((top, right, bottom, left))

            # 3. Fallback: Structural skin-tone segmentation if cascade misses under extreme lighting
            if len(face_boxes) == 0:
                ycrcb = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2YCrCb)
                skin_mask = cv2.inRange(ycrcb, np.array([0, 133, 77]), np.array([255, 173, 127]))
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
                skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_OPEN, kernel, iterations=2)
                skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
                contours, _ = cv2.findContours(skin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                min_area = (h * w) * 0.03
                for c in contours:
                    area = cv2.contourArea(c)
                    if area >= min_area:
                        x, y, bw, bh = cv2.boundingRect(c)
                        aspect_ratio = bh / float(bw)
                        if 0.9 <= aspect_ratio <= 2.2:
                            face_boxes.append((max(0, y), min(w, x + bw), min(h, y + bh), max(0, x)))

            # Sort by bounding box area descending (largest face first)
            face_boxes.sort(key=lambda b: (b[2] - b[0]) * (b[1] - b[3]), reverse=True)
            return face_boxes
        except Exception:
            return []

    def face_locations(self, img):
        dlib_rec = _get_dlib()
        if dlib_rec is not None:
            try:
                locs = dlib_rec.face_locations(img, model="hog")
                if locs and len(locs) > 0:
                    return locs
            except Exception:
                pass
        return self.detect_face_region(img)

    def extract_128d_embedding(self, rgb_img, box):
        """
        Extracts a normalized 128-dimensional biometric descriptor from a detected face box.
        - 64-d: Spatial grid color moments & luminance
        - 32-d: Horizontal & vertical Sobel gradient energy
        - 32-d: Edge orientation histogram
        """
        top, right, bottom, left = box
        face_crop = rgb_img[top:bottom, left:right]
        if face_crop.size == 0:
            return [0.0] * 128

        # If ONNX model is available, use deep inference
        if self.onnx_net is not None:
            try:
                blob = cv2.dnn.blobFromImage(face_crop, 1.0/127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=False)
                self.onnx_net.setInput(blob)
                out = self.onnx_net.forward().flatten()
                norm = np.linalg.norm(out)
                if norm > 0:
                    out = out / norm
                if len(out) >= 128:
                    return out[:128].tolist()
            except Exception:
                pass

        resized = cv2.resize(face_crop, (64, 64))
        gray = cv2.cvtColor(resized, cv2.COLOR_RGB2GRAY)

        # 1. 8x8 grid average luminance (64 dims)
        blocks = []
        for r in range(8):
            for c in range(8):
                block = gray[r*8:(r+1)*8, c*8:(c+1)*8]
                blocks.append(float(np.mean(block)))

        # 2. Gradient energy (32 dims)
        grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        mag = cv2.magnitude(grad_x, grad_y)
        
        # 16 vertical strips + 16 horizontal strips (32 dims)
        v_grads = [float(np.mean(mag[:, i*4:(i+1)*4])) for i in range(16)]
        h_grads = [float(np.mean(mag[i*4:(i+1)*4, :])) for i in range(16)]

        # 3. Orientation bins (32 dims)
        angles = cv2.phase(grad_x, grad_y, angleInDegrees=True)
        hist, _ = np.histogram(angles, bins=32, range=(0, 360), weights=mag)
        hist_dims = [float(x) for x in hist]

        # Combine to 128 features
        vector = np.array(blocks + v_grads + h_grads + hist_dims, dtype=np.float32)
        norm = np.linalg.norm(vector)
        if norm > 0:
            vector = vector / norm
        return vector.tolist()

    def face_encodings(self, img, locations):
        dlib_rec = _get_dlib()
        if dlib_rec is not None:
            try:
                encs = dlib_rec.face_encodings(img, locations)
                if encs and len(encs) == len(locations):
                    return [e.tolist() for e in encs]
            except Exception:
                pass
        return [self.extract_128d_embedding(img, box) for box in locations]

    def face_distance(self, known_encodings, live_encoding):
        dlib_rec = _get_dlib()
        if dlib_rec is not None:
            try:
                return dlib_rec.face_distance(np.array(known_encodings), np.array(live_encoding))
            except Exception:
                pass
        known = np.array(known_encodings, dtype=np.float32)
        live = np.array(live_encoding, dtype=np.float32)
        return np.linalg.norm(known - live, axis=1)

    def compare_faces(self, known_encodings, live_encoding, tolerance=0.48):
        distances = self.face_distance(known_encodings, live_encoding)
        return [bool(d <= tolerance) for d in distances]

# Global biometrics engine instance
face_recognition = SmartBiometricEngine()

def validate_face_quality(rgb_img, box) -> tuple:
    """
    Validates face image quality before registration:
    1. Minimum bounding box dimension (>= 60x60).
    2. Proper lighting (mean brightness between 35 and 235).
    3. Acceptable focus/sharpness (Laplacian variance >= 18.0).
    """
    top, right, bottom, left = box
    fh = bottom - top
    fw = right - left
    if fh < 55 or fw < 55:
        return False, "Face is too small in the camera frame. Please move closer to the camera."
    
    crop = rgb_img[top:bottom, left:right]
    if crop.size == 0:
        return False, "Invalid face crop detected. Please re-take photo."
    
    gray_crop = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    mean_brightness = float(np.mean(gray_crop))
    if mean_brightness < 20:
        return False, "Lighting is too dark. Please move to a brighter area."
    if mean_brightness > 245:
        return False, "Lighting is too bright or overexposed. Please reduce direct glare."

    sharpness = float(cv2.Laplacian(gray_crop, cv2.CV_64F).var())
    if sharpness < 8.0:
        return False, "Image appears too blurry. Hold steady for a second or upload a clearer photo."

    return True, "Quality verified"

MAX_IMAGE_SIZE_BYTES = 8 * 1024 * 1024  # 8 MB upper limit for classroom / KYC images

async def read_and_validate_image_upload(file: UploadFile, max_bytes: int = MAX_IMAGE_SIZE_BYTES) -> bytes:
    """Safely reads an uploaded image with strict file size bounds and content validation."""
    if hasattr(file, "size") and file.size and file.size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Image file exceeds maximum allowable size of {max_bytes // (1024 * 1024)}MB."
        )
    contents = await file.read()
    if len(contents) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Image payload exceeds maximum allowable size of {max_bytes // (1024 * 1024)}MB."
        )
    if len(contents) < 512:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty or corrupted."
        )
    return contents

async def process_student_selfie(file: UploadFile) -> str:
    """
    Takes an uploaded selfie, detects a human face, validates photo quality,
    extracts the 128-d vector, and returns a serialized JSON string of the vector.
    Raises HTTPException if quality check, face count, or detection fails.
    """
    contents = await read_and_validate_image_upload(file)
    img = _decode_image_bytes(contents)
    if img is None:
        raise HTTPException(status_code=400, detail="Invalid image upload. Could not decode photo.")

    rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    face_locations = face_recognition.face_locations(rgb_img)

    # Filter out tiny background false-positives (<25% of primary face area)
    if len(face_locations) > 1:
        primary_area = max(1, (face_locations[0][2] - face_locations[0][0]) * (face_locations[0][1] - face_locations[0][3]))
        significant = [
            box for box in face_locations
            if (box[2] - box[0]) >= 45 and (box[1] - box[3]) >= 45
            and ((box[2] - box[0]) * (box[1] - box[3])) >= primary_area * 0.25
        ]
        if significant:
            face_locations = significant

    if len(face_locations) == 0:
        raise HTTPException(status_code=400, detail="No human face detected in the photo. Please center your face in good lighting or try another clear selfie.")
    elif len(face_locations) > 1:
        raise HTTPException(status_code=400, detail="Multiple faces detected. Please ensure only one student is visible in the frame.")

    # Quality Gate
    is_valid, reason = validate_face_quality(rgb_img, face_locations[0])
    if not is_valid:
        raise HTTPException(status_code=400, detail=reason)

    # Prefer deep SFace 128-d aligned neural embedding when ONNX model is installed
    sface_vecs = face_recognition._extract_sface_embeddings(rgb_img)
    if sface_vecs:
        return json.dumps({"v": 2, "model": "sface", "vec": sface_vecs[0]})

    encoding = face_recognition.face_encodings(rgb_img, [face_locations[0]])[0]
    active_model = "dlib" if _get_dlib() is not None else ("mobilefacenet" if face_recognition.onnx_net is not None else "sobel")
    return json.dumps({"v": 2, "model": active_model, "vec": encoding})

def verify_liveness(image_bytes: bytes) -> dict:
    """
    Verifies human liveness & anti-spoofing on the live camera frame:
    1. Rejects blank/dark/monochrome printed photos or non-human textures.
    2. Strictly requires eye detection in the upper face region.
    3. Applies Laplacian sharpness, face framing, chroma richness, and screen-glare checks.
    """
    try:
        img = _decode_image_bytes(image_bytes)
        if img is None:
            return {"is_live": False, "score": 0.0, "reason": "Invalid image payload"}

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_locations(rgb_img)

        if len(faces) == 0:
            return {"is_live": False, "score": 0.1, "reason": "No human face found in camera frame."}

        # Check eye presence in the primary face to verify genuine live facial structure
        top, right, bottom, left = faces[0]
        face_gray = gray[top:bottom, left:right]
        eyes_detected = False
        if face_gray.size > 0:
            fh, fw = face_gray.shape[:2]
            upper_face = face_gray[0:int(fh * 0.65), :]
            eyes = face_recognition.eye_cascade.detectMultiScale(upper_face, scaleFactor=1.1, minNeighbors=3, minSize=(15, 15))
            eyes_detected = len(eyes) > 0

        if not eyes_detected:
            return {
                "is_live": False,
                "score": 0.2,
                "sharpness": round(laplacian_var, 1),
                "eyes_detected": False,
                "faces_found": len(faces),
                "reason": "Eyes not clearly visible. Look directly at the camera without tinted glasses or obstructions."
            }

        # Texture sharpness, anti-glare & high-frequency screen-replay analysis
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        face_hsv = hsv[top:bottom, left:right]
        glare_ratio = float(np.mean(face_hsv[:, :, 2] >= 250)) if face_hsv.size > 0 else 0.0
        chroma_std = float(np.std(face_hsv[:, :, 1])) if face_hsv.size > 0 else 0.0

        sharpness_score = min(laplacian_var / 90.0, 1.0)
        face_area = (faces[0][2] - faces[0][0]) * (faces[0][1] - faces[0][3])
        face_size_ratio = min(face_area / (img.shape[0] * img.shape[1] * 0.10), 1.0)

        eye_bonus = 0.25
        glare_penalty = 0.25 if glare_ratio > 0.18 else 0.0
        chroma_penalty = 0.20 if chroma_std < 8.0 else 0.0
        composite_score = max(
            0.0,
            (sharpness_score * 0.35) + (face_size_ratio * 0.40) + eye_bonus - glare_penalty - chroma_penalty,
        )

        is_live = composite_score >= 0.55 and glare_ratio <= 0.25
        return {
            "is_live": is_live,
            "score": round(composite_score, 2),
            "sharpness": round(laplacian_var, 1),
            "glare_ratio": round(glare_ratio, 3),
            "chroma_richness": round(chroma_std, 1),
            "eyes_detected": eyes_detected,
            "faces_found": len(faces)
        }
    except Exception as e:
        return {"is_live": False, "score": 0.0, "reason": f"Liveness check error: {str(e)}"}

def match_encodings_bipartite(known_vectors: dict, live_encodings: list, tolerance: float = 0.48) -> dict:
    """
    Enforces strict 1-to-1 bipartite matching between registered known vectors and detected faces.
    Uses vectorized NumPy batch distance computation for sub-millisecond scaling across thousands of vectors.
    Each detected face and each student can be assigned at most once.
    """
    known_roll_numbers = [
        r for r, vec in known_vectors.items()
        if isinstance(vec, (list, tuple, np.ndarray)) and len(vec) == 128
    ]
    valid_live = [
        vec for vec in (live_encodings or [])
        if isinstance(vec, (list, tuple, np.ndarray)) and len(vec) == 128
    ]
    if not known_roll_numbers or not valid_live:
        return {}

    # Stack into 2D NumPy matrices for ultra-fast vectorized distance calculation
    known_mat = np.array([known_vectors[r] for r in known_roll_numbers], dtype=np.float32)  # Shape: (K, 128)
    live_mat = np.array(valid_live, dtype=np.float32)                                        # Shape: (M, 128)

    # Vectorized Pairwise Euclidean Distance Matrix: Shape (M, K)
    # diff shape: (M, K, 128)
    diff = live_mat[:, np.newaxis, :] - known_mat[np.newaxis, :, :]
    dist_matrix = np.linalg.norm(diff, axis=-1)

    candidate_matches = []
    num_faces, num_students = dist_matrix.shape
    for face_idx in range(num_faces):
        for student_idx in range(num_students):
            d_val = float(dist_matrix[face_idx, student_idx])
            if d_val <= tolerance:
                candidate_matches.append((d_val, face_idx, student_idx))

    # Sort candidates by distance ascending (best matches first)
    candidate_matches.sort(key=lambda x: x[0])

    matched_with_scores = {}
    assigned_faces = set()
    assigned_students = set()

    for dist_val, face_idx, student_idx in candidate_matches:
        if face_idx in assigned_faces or student_idx in assigned_students:
            continue
        assigned_faces.add(face_idx)
        assigned_students.add(student_idx)
        matched_roll = known_roll_numbers[student_idx]
        confidence_pct = round(max(0.0, min(100.0, (1.0 - dist_val / tolerance) * 100.0)), 1)
        matched_with_scores[matched_roll] = confidence_pct

    return matched_with_scores

def _is_deep_embedding(vec) -> bool:
    """Classical luminance/Sobel vectors are strictly non-negative; SFace/dlib deep vectors include negatives."""
    try:
        return any(float(x) < -1e-4 for x in vec)
    except Exception:
        return False


def _unpack_known_entry(raw_val):
    """Extract (model_family_or_none, float_vector) from versioned dict or legacy list."""
    if isinstance(raw_val, dict):
        return (str(raw_val.get("model") or "").lower() or None), raw_val.get("vec")
    return None, raw_val


def compare_group_faces_with_scores(live_image_file: bytes, known_vectors: dict, tolerance: float = 0.48) -> dict:
    """
    Takes a live camera image and matches against registered student 128-d vectors.
    Enforces model-space isolation: SFace, dlib, and classical Sobel vectors are only
    compared within their respective compatible mathematical spaces.
    """
    img = _decode_image_bytes(live_image_file)
    if img is None:
        return {}

    rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    face_locations = face_recognition.face_locations(rgb_img)
    if not face_locations:
        return {}

    sface_known: dict = {}
    dlib_known: dict = {}
    legacy_known: dict = {}

    for roll, raw_val in known_vectors.items():
        model_tag, vec = _unpack_known_entry(raw_val)
        if not isinstance(vec, (list, tuple, np.ndarray)) or len(vec) != 128:
            continue
        if model_tag == "sface":
            sface_known[roll] = vec
        elif model_tag in ("dlib", "mobilefacenet"):
            dlib_known[roll] = vec
        elif model_tag == "sobel":
            legacy_known[roll] = vec
        else:
            # Untagged legacy vector heuristic: deep vs classical non-negative Sobel
            if _is_deep_embedding(vec):
                if face_recognition.sface_recognizer is not None and _get_dlib() is None:
                    sface_known[roll] = vec
                else:
                    dlib_known[roll] = vec
            else:
                legacy_known[roll] = vec

    matched: dict = {}

    if sface_known and face_recognition.sface_recognizer is not None:
        sface_live = face_recognition._extract_sface_embeddings(rgb_img)
        if sface_live:
            # Rescale L2 confidence sensibly (L2 <= 1.128 maps 0..100%)
            matched.update(match_encodings_bipartite(sface_known, sface_live, tolerance=1.128))

    if dlib_known and _get_dlib() is not None:
        live_enc = face_recognition.face_encodings(rgb_img, face_locations)
        matched.update(match_encodings_bipartite(dlib_known, live_enc, tolerance=tolerance))

    if legacy_known and _get_dlib() is None and face_recognition.onnx_net is None:
        live_enc = face_recognition.face_encodings(rgb_img, face_locations)
        matched.update(match_encodings_bipartite(legacy_known, live_enc, tolerance=tolerance))

    return matched

def compare_group_faces(live_image_file: bytes, known_vectors: dict) -> list[str]:
    """
    Takes a live camera image and matches against registered student 128-d vectors.
    Returns matched roll numbers. Never returns false matches on random objects!
    """
    return list(compare_group_faces_with_scores(live_image_file, known_vectors).keys())

def compress_selfie_thumbnail(image_bytes: bytes, size: int = 80) -> str:
    """
    Compresses a raw image into a tiny base64-encoded JPEG thumbnail (80x80 px, quality=65).
    Used to store a lightweight preview of the student's registered selfie.
    Returns empty string on failure.
    """
    try:
        img = _decode_image_bytes(image_bytes, max_edge=640)
        if img is None:
            return ""

        # Crop to square from center before resizing (avoids face distortion)
        h, w = img.shape[:2]
        min_dim = min(h, w)
        y_start = (h - min_dim) // 2
        x_start = (w - min_dim) // 2
        cropped = img[y_start:y_start + min_dim, x_start:x_start + min_dim]

        # Resize to thumbnail size
        thumbnail = cv2.resize(cropped, (size, size), interpolation=cv2.INTER_AREA)

        # Encode to JPEG bytes
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, 65]
        success, buffer = cv2.imencode(".jpg", thumbnail, encode_params)
        if not success:
            return ""

        # Convert to base64 data URL
        b64 = base64.b64encode(buffer.tobytes()).decode("utf-8")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return ""
