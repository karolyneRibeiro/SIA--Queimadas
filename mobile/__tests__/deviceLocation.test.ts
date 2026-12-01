import { NativeModules, PermissionsAndroid } from 'react-native';
import { captureDeviceLocation } from '../src/deviceLocation';

test('captura posição com permissão e rejeita coordenada inválida', async () => {
  jest.mocked(PermissionsAndroid.check).mockResolvedValue(true);
  const location = { latitude: -23.5, longitude: -46.6,
    accuracyMeters: 20, capturedAtMs: 1760000000000 };
  NativeModules.EmergencyAlerts.getCurrentLocation.mockResolvedValueOnce(location);
  expect(await captureDeviceLocation()).toEqual(location);
  NativeModules.EmergencyAlerts.getCurrentLocation.mockResolvedValueOnce({
    ...location, latitude: 100,
  });
  expect(await captureDeviceLocation()).toBeNull();
});

test('sem permissão não consulta a localização nativa', async () => {
  jest.mocked(PermissionsAndroid.check).mockResolvedValue(false);
  expect(await captureDeviceLocation(true)).toBeNull();
  expect(NativeModules.EmergencyAlerts.getCurrentLocation).not.toHaveBeenCalled();
});
