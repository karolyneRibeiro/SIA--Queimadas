import { NativeModules, Platform } from 'react-native';
import { EmergencyAlert, parseAlert } from './alerts';
import { reportAlertReceipt } from './alertReceipt';

export type Capabilities = {
  overlay: boolean;
  battery: boolean;
  fullScreen: boolean;
  notifications: boolean;
  alarmAllowed: boolean;
};
export type BackgroundLocationStatus = {
  enabled: boolean;
  permitted: boolean;
  lastUploadAtMs: number;
};
type EmergencyBridge = {
  getUpdateInfo(): Promise<string>;
  checkForUpdates(): Promise<string>;
  changeTesterAccount(): Promise<string>;
  enterBackground(): Promise<void>;
  scheduleLockScreenTest(type: 'populacao' | 'servicos'): Promise<void>;
  showAlert(
    json: string,
    background: boolean,
    messageId: string,
  ): Promise<void>;
  showMonitoringNotice(json: string, simulation: boolean): Promise<boolean>;
  getAutomaticAlertsOptIn(): Promise<boolean>;
  setAutomaticAlertsOptIn(enabled: boolean): Promise<void>;
  getActiveAlert(): Promise<string | null>;
  acknowledge(): Promise<void>;
  getCapabilities(): Promise<Capabilities>;
  openSettings(kind: string): Promise<void>;
  getSetupStage(): Promise<number>;
  setSetupStage(stage: number): Promise<void>;
  getBackgroundLocationStatus(): Promise<BackgroundLocationStatus>;
  startBackgroundLocation(): Promise<void>;
  stopBackgroundLocation(): Promise<void>;
};

function bridge(): EmergencyBridge {
  if (Platform.OS !== 'android' || !NativeModules.EmergencyAlerts) {
    throw new Error(
      'Os alertas de emergência estão disponíveis no aplicativo Android.',
    );
  }
  return NativeModules.EmergencyAlerts as EmergencyBridge;
}

export async function receiveAlert(
  data: unknown,
  background: boolean,
  messageId = '',
) {
  const alert = parseAlert(data);
  const monitoring = typeof data === 'object' && data !== null &&
    (data as Record<string, unknown>).alerta_automatico === '1';
  if (monitoring) {
    const simulation = (data as Record<string, unknown>).simulacao === '1';
    const shown = await bridge().showMonitoringNotice(JSON.stringify(alert), simulation);
    if (shown) {
      try {
        await reportAlertReceipt(alert.receipt_id, 'received');
      } catch (error) {
        console.warn('Confirmação de recebimento pendente:', error);
      }
    }
    return null;
  }
  await bridge().showAlert(JSON.stringify(alert), background, messageId);
  try {
    await reportAlertReceipt(alert.receipt_id, 'received');
  } catch (error) {
    console.warn('Confirmação de recebimento pendente:', error);
  }
  return alert;
}

export async function getActiveAlert(): Promise<EmergencyAlert | null> {
  const json = await bridge().getActiveAlert();
  return json ? parseAlert(JSON.parse(json)) : null;
}

export const acknowledgeAlert = () => bridge().acknowledge();
export const enterBackground = () => bridge().enterBackground();
export const scheduleLockScreenTest = (type: 'populacao' | 'servicos') =>
  bridge().scheduleLockScreenTest(type);
export const getCapabilities = () => bridge().getCapabilities();
export const openPermissionSettings = (kind: string) =>
  bridge().openSettings(kind);
export const getSetupStage = () => bridge().getSetupStage();
export const setSetupStage = (stage: number) => bridge().setSetupStage(stage);
export const getBackgroundLocationStatus = () => bridge().getBackgroundLocationStatus();
export const startBackgroundLocation = () => bridge().startBackgroundLocation();
export const stopBackgroundLocation = () => bridge().stopBackgroundLocation();
export const getAutomaticAlertsOptIn = () => bridge().getAutomaticAlertsOptIn();
export const setAutomaticAlertsOptIn = (enabled: boolean) =>
  bridge().setAutomaticAlertsOptIn(enabled);

export type UpdateInfo = { version: string; channel: string; status: string; needsTesterSignIn?: boolean };
export const getUpdateInfo = async (): Promise<UpdateInfo> =>
  JSON.parse(await bridge().getUpdateInfo());
export const checkForUpdates = async (): Promise<UpdateInfo> =>
  JSON.parse(await bridge().checkForUpdates());
export const changeTesterAccount = async (): Promise<UpdateInfo> =>
  JSON.parse(await bridge().changeTesterAccount());
