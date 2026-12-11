import AsyncStorage from '@react-native-async-storage/async-storage';

let SecureStoreModule = null;
try {
  SecureStoreModule = require('expo-secure-store');
} catch {
  SecureStoreModule = null;
}

export const getStoredAuthUser = async (key) => {
  if (SecureStoreModule) {
    try {
      const secureVal = await SecureStoreModule.getItemAsync(key);
      if (secureVal) return secureVal;
    } catch { }
  }
  const legacyVal = await AsyncStorage.getItem(key);
  if (legacyVal && SecureStoreModule && legacyVal.length <= 2048) {
    try {
      await SecureStoreModule.setItemAsync(key, legacyVal);
      await AsyncStorage.removeItem(key);
    } catch { }
  }
  return legacyVal;
};

export const setStoredAuthUser = async (key, value) => {
  if (SecureStoreModule && value && value.length <= 2048) {
    try {
      await SecureStoreModule.setItemAsync(key, value);
      await AsyncStorage.removeItem(key);
      return;
    } catch { }
  }
  await AsyncStorage.setItem(key, value);
};

export const removeStoredAuthUser = async (key) => {
  if (SecureStoreModule) {
    try { await SecureStoreModule.deleteItemAsync(key); } catch { }
  }
  try { await AsyncStorage.removeItem(key); } catch { }
};

