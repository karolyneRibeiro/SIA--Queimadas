import { setBackgroundMessageHandler } from '@react-native-firebase/messaging';
import { NativeModules } from 'react-native';

test('entrypoint registra handler e processa data message em background', async () => {
  require('../index');
  const callback = jest.mocked(setBackgroundMessageHandler).mock.calls[0][1];
  const data = {
    tipo_alerta: 'populacao',
    nivel_perigo: 'alto',
    instrucao: 'Teste',
  };
  await callback({ data, messageId: 'background-1' });
  expect(NativeModules.EmergencyAlerts.showAlert).toHaveBeenCalledWith(
    JSON.stringify(data),
    true,
    'background-1',
  );
});
