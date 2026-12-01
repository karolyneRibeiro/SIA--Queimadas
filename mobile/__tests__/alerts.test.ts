import { parseAlert, routeUrl } from '../src/alerts';
import { receiveAlert } from '../src/emergency';
import { NativeModules } from 'react-native';
import { setDoc } from '@react-native-firebase/firestore';

const population = {
  tipo_alerta: 'populacao',
  nivel_perigo: 'alto',
  instrucao: 'Evacue a área',
};
const service = {
  ...population,
  tipo_alerta: 'servicos',
  coordenadas: '-23.5505, -46.6333',
};

test('aceita os dois payloads definidos na documentação', () => {
  expect(parseAlert(population)).toEqual(population);
  expect(parseAlert(service)).toEqual(service);
});
test.each([
  undefined,
  {},
  { ...population, tipo_alerta: 'outro' },
  { ...population, instrucao: ' ' },
  { ...population, nivel_perigo: '' },
])('rejeita payload inválido %p', value => {
  expect(() => parseAlert(value)).toThrow();
});
test.each([
  undefined,
  '',
  'abc',
  ', ',
  '91, 0',
  '0, -181',
  'NaN, 0',
  '0, Infinity',
  '1,2,3',
])('rejeita coordenadas inválidas %p', coordenadas => {
  expect(() => parseAlert({ ...service, coordenadas })).toThrow();
});
test('gera geo intent com coordenadas válidas', () => {
  expect(routeUrl(parseAlert(service))).toBe(
    'geo:-23.5505,-46.6333?q=-23.5505,-46.6333',
  );
  expect(() => routeUrl(parseAlert(population))).toThrow();
});
test('entrega mensagem de background à camada nativa e preserva identidade FCM', async () => {
  await receiveAlert(service, true, 'id-123');
  expect(NativeModules.EmergencyAlerts.showAlert).toHaveBeenCalledWith(
    JSON.stringify(service),
    true,
    'id-123',
  );
});
test('mensagem inválida não inicia a sirene', async () => {
  await expect(receiveAlert({}, true)).rejects.toThrow();
  expect(NativeModules.EmergencyAlerts.showAlert).not.toHaveBeenCalled();
});

test('foco automático usa aviso informativo, sem sirene nem tela de emergência', async () => {
  const data = { ...population, alerta_automatico: '1', simulacao: '0' };
  await receiveAlert(data, true, 'fcm-monitoring');
  expect(NativeModules.EmergencyAlerts.showMonitoringNotice).toHaveBeenCalledWith(
    JSON.stringify(population), false,
  );
  expect(NativeModules.EmergencyAlerts.showAlert).not.toHaveBeenCalled();
});

test('simulação usa canal informativo identificado', async () => {
  const data = { ...population, alerta_automatico: '1', simulacao: '1' };
  await receiveAlert(data, false, 'fcm-simulation');
  expect(NativeModules.EmergencyAlerts.showMonitoringNotice).toHaveBeenCalledWith(
    JSON.stringify(population), true,
  );
  expect(NativeModules.EmergencyAlerts.showAlert).not.toHaveBeenCalled();
});

test('confirma o recebimento somente após a camada nativa aceitar o alerta', async () => {
  const data = { ...population, receipt_id: 'a'.repeat(32) };
  await receiveAlert(data, false, 'fcm-id');
  expect(NativeModules.EmergencyAlerts.showAlert).toHaveBeenCalledWith(
    JSON.stringify(data), false, 'fcm-id',
  );
  expect(setDoc).toHaveBeenCalledWith('alert_receipts/' + data.receipt_id, {
    uid: 'uid-de-teste', status: 'received', updatedAt: 'timestamp-do-servidor',
  });
  expect(NativeModules.EmergencyAlerts.showAlert.mock.invocationCallOrder[0]).toBeLessThan(
    (setDoc as jest.Mock).mock.invocationCallOrder[0],
  );
});

test('falha da apresentação não informa recebimento', async () => {
  NativeModules.EmergencyAlerts.showAlert.mockRejectedValueOnce(new Error('restrição do Android'));
  await expect(receiveAlert({ ...population, receipt_id: 'a'.repeat(32) }, true)).rejects.toThrow();
  expect(setDoc).not.toHaveBeenCalled();
});
