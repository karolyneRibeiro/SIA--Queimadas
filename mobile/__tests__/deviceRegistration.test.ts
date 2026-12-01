import { getAuth, signInAnonymously } from '@react-native-firebase/auth';
import { setDoc, updateDoc } from '@react-native-firebase/firestore';
import { NativeModules } from 'react-native';
import { registerDevice, saveAutomaticAlertsOptIn } from '../src/deviceRegistration';

test('registra token na instalação já autenticada', async () => {
  const uid = await registerDevice(' token-atual ');
  expect(uid).toBe('uid-de-teste');
  expect(setDoc).toHaveBeenCalledWith('prototype_devices/uid-de-teste',
    expect.objectContaining({ fcmToken: 'token-atual', platform: 'android',
      model: 'CPH2695', manufacturer: 'OPPO', versionName: '1.1.7', versionCode: 7 }),
    { merge: true });
  expect(NativeModules.EmergencyAlerts.getDeviceInfo).toHaveBeenCalledTimes(1);
  expect(signInAnonymously).not.toHaveBeenCalled();
});

test('registra última coordenada sem apagar campos anteriores do Firestore', async () => {
  const position = { latitude: -23.5, longitude: -46.6,
    accuracyMeters: 25, capturedAtMs: 1760000000000 };
  await registerDevice('token-atual', position);
  expect(setDoc).toHaveBeenCalledWith('prototype_devices/uid-de-teste',
    expect.objectContaining({ lastLocation: position }), { merge: true });
  await registerDevice('token-renovado');
  expect(setDoc).toHaveBeenLastCalledWith('prototype_devices/uid-de-teste',
    expect.not.objectContaining({ lastLocation: expect.anything() }), { merge: true });
});

test('cria sessão anônima para primeira abertura', async () => {
  jest.mocked(getAuth).mockReturnValueOnce({ currentUser: null } as ReturnType<typeof getAuth>);
  await registerDevice('token-novo');
  expect(signInAnonymously).toHaveBeenCalledTimes(1);
  expect(setDoc).toHaveBeenCalledTimes(1);
});

test('não acessa Firebase sem token', async () => {
  await expect(registerDevice(' ')).rejects.toThrow('Token FCM indisponível');
  expect(getAuth).not.toHaveBeenCalled();
  expect(NativeModules.EmergencyAlerts.getDeviceInfo).not.toHaveBeenCalled();
});

test('aceite é enviado à nuvem antes de ativar localmente', async () => {
  await saveAutomaticAlertsOptIn(true);
  expect(updateDoc).toHaveBeenCalledWith('prototype_devices/uid-de-teste',
    expect.objectContaining({ autoAlertsOptIn: true }));
  expect(NativeModules.EmergencyAlerts.setAutomaticAlertsOptIn).toHaveBeenCalledWith(true);
  expect((updateDoc as jest.Mock).mock.invocationCallOrder[0]).toBeLessThan(
    NativeModules.EmergencyAlerts.setAutomaticAlertsOptIn.mock.invocationCallOrder[0]);
});

test('revogação bloqueia imediatamente o aviso local', async () => {
  await saveAutomaticAlertsOptIn(false);
  expect(NativeModules.EmergencyAlerts.setAutomaticAlertsOptIn).toHaveBeenCalledWith(false);
  expect(NativeModules.EmergencyAlerts.setAutomaticAlertsOptIn.mock.invocationCallOrder[0])
    .toBeLessThan((updateDoc as jest.Mock).mock.invocationCallOrder[0]);
});
