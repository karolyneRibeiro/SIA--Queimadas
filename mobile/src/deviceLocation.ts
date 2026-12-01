import { NativeModules, PermissionsAndroid, Platform } from 'react-native';

export type DeviceLocation = {
  latitude: number;
  longitude: number;
  accuracyMeters: number;
  capturedAtMs: number;
};

let permissionRequested = false;

/** Busca uma coordenada ao abrir o app; não acompanha o aparelho em segundo plano. */
export async function captureDeviceLocation(forcePrompt = false): Promise<DeviceLocation | null> {
  if (Platform.OS !== 'android') return null;
  const fine = PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION;
  const coarse = PermissionsAndroid.PERMISSIONS.ACCESS_COARSE_LOCATION;
  let authorized = await PermissionsAndroid.check(fine) || await PermissionsAndroid.check(coarse);
  if (!authorized && (!permissionRequested || forcePrompt)) {
    permissionRequested = true;
    const result = await PermissionsAndroid.requestMultiple([fine, coarse]);
    authorized = result[fine] === PermissionsAndroid.RESULTS.GRANTED ||
      result[coarse] === PermissionsAndroid.RESULTS.GRANTED;
  }
  if (!authorized) return null;
  const location: DeviceLocation | null = await NativeModules.EmergencyAlerts.getCurrentLocation();
  if (!location || !Number.isFinite(location.latitude) ||
      !Number.isFinite(location.longitude) ||
      Math.abs(location.latitude) > 90 || Math.abs(location.longitude) > 180 ||
      !Number.isFinite(location.capturedAtMs) || location.capturedAtMs <= 0 ||
      !Number.isFinite(location.accuracyMeters) || location.accuracyMeters < 0) {
    return null;
  }
  return location;
}
