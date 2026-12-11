"""
Smart Attendance - Real-Time WebSocket Connection Manager
Provides live roster streaming, broadcast alerts, and session synchronization.
"""

from fastapi import WebSocket
from typing import Dict, List, Any, Optional
import json
import asyncio
import time

class ConnectionManager:
    def __init__(self):
        # Maps session_id (int) -> List of connected active WebSockets
        self.active_session_connections: Dict[int, List[WebSocket]] = {}
        # Global listeners (e.g. Admin, HOD, Teacher, Student portals & mobile app)
        self.global_connections: List[WebSocket] = []
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.global_version: int = 1
        self.last_changed_domains: List[str] = []
        self.last_changed_ts: float = time.time()

    def set_event_loop(self, loop: Optional[asyncio.AbstractEventLoop]):
        if loop is not None:
            self.loop = loop

    async def connect_session(self, session_id: int, websocket: WebSocket, subprotocol: Optional[str] = None):
        try:
            self.set_event_loop(asyncio.get_running_loop())
        except RuntimeError:
            pass
        await websocket.accept(subprotocol=subprotocol)
        if session_id not in self.active_session_connections:
            self.active_session_connections[session_id] = []
        self.active_session_connections[session_id].append(websocket)

    def disconnect_session(self, session_id: int, websocket: WebSocket):
        if session_id in self.active_session_connections:
            if websocket in self.active_session_connections[session_id]:
                self.active_session_connections[session_id].remove(websocket)
            if not self.active_session_connections[session_id]:
                del self.active_session_connections[session_id]

    async def connect_global(self, websocket: WebSocket, subprotocol: Optional[str] = None):
        try:
            self.set_event_loop(asyncio.get_running_loop())
        except RuntimeError:
            pass
        await websocket.accept(subprotocol=subprotocol)
        if websocket not in self.global_connections:
            self.global_connections.append(websocket)

    def disconnect_global(self, websocket: WebSocket):
        if websocket in self.global_connections:
            self.global_connections.remove(websocket)

    async def broadcast_to_session(self, session_id: int, event_type: str, data: Dict[str, Any]):
        """
        Broadcasts an event to all clients actively watching this session (e.g. Teacher projector screen).
        """
        payload = {
            "type": event_type,
            "session_id": session_id,
            "data": data
        }
        raw_msg = json.dumps(payload)
        connections = list(self.active_session_connections.get(session_id, []))
        dead_connections = []
        for ws in connections:
            try:
                await ws.send_text(raw_msg)
            except Exception:
                dead_connections.append(ws)

        for dead in dead_connections:
            self.disconnect_session(session_id, dead)

    async def broadcast_global(self, event_type: str, data: Dict[str, Any]):
        """
        Broadcasts an event to all global listeners.
        """
        payload = {
            "type": event_type,
            "version": self.global_version,
            "data": data
        }
        raw_msg = json.dumps(payload)
        dead = []
        for ws in list(self.global_connections):
            try:
                await ws.send_text(raw_msg)
            except Exception:
                dead.append(ws)
        for d in dead:
            self.disconnect_global(d)

    def emit_global_sync(self, event_type: str, data: Dict[str, Any]):
        """
        Thread-safe emitter callable from sync FastAPI routes and SQLAlchemy after_commit hooks.
        Always advances monotonic global_version and broadcasts to connected global listeners.
        """
        self.global_version += 1
        domains = data.get("domains") if isinstance(data, dict) else None
        if isinstance(domains, list):
            self.last_changed_domains = list(domains)
        self.last_changed_ts = time.time()

        if not self.global_connections:
            return

        loop = self.loop
        if loop is None or loop.is_closed():
            return

        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is loop:
            loop.create_task(self.broadcast_global(event_type, data))
        else:
            try:
                asyncio.run_coroutine_threadsafe(self.broadcast_global(event_type, data), loop)
            except Exception:
                pass

# Global singleton connection manager
ws_manager = ConnectionManager()
