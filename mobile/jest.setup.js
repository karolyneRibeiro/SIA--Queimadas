/* eslint-env jest */
jest.mock('@react-native-firebase/messaging', () => ({
  getMessaging: jest.fn(() => ({})),
  getToken: jest.fn(async () => 'token-de-teste'),
  onTokenRefresh: jest.fn(() => jest.fn()),
  onMessage: jest.fn(() => jest.fn()),
  setBackgroundMessageHandler: jest.fn(),
}));

jest.mock('@react-native-firebase/auth', () => ({
  getAuth: jest.fn(() => ({ currentUser: { uid: 'uid-de-teste' } })),
  signInAnonymously: jest.fn(async () => ({ user: { uid: 'uid-de-teste' } })),
}));

jest.mock('@react-native-firebase/firestore', () => ({
  getFirestore: jest.fn(() => ({})),
  doc: jest.fn((_db, collection, uid) => `${collection}/${uid}`),
  serverTimestamp: jest.fn(() => 'timestamp-do-servidor'),
  setDoc: jest.fn(async () => {}),
  updateDoc: jest.fn(async () => {}),
}));

jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }) => children,
  SafeAreaView: require('react-native').View,
}));

const { NativeModules, AppState, PermissionsAndroid } = require('react-native');
PermissionsAndroid.check = jest.fn(async () => false);
PermissionsAndroid.requestMultiple = jest.fn(async () => ({}));
let active = null;
let setupStage = 5;
NativeModules.EmergencyAlerts = {
  getDeviceInfo: jest.fn(async () => ({
    model: 'CPH2695', manufacturer: 'OPPO', versionName: '1.1.7', versionCode: 7,
  })),
  getCurrentLocation: jest.fn(async () => null),
  getBackgroundLocationStatus: jest.fn(async () => ({ enabled: false, permitted: false, lastUploadAtMs: 0 })),
  startBackgroundLocation: jest.fn(async () => {}),
  stopBackgroundLocation: jest.fn(async () => {}),
  getUpdateInfo: jest.fn(async () => JSON.stringify({
    version: '1.1.6', channel: 'beta', status: 'Aguardando primeira consulta.',
  })),
  checkForUpdates: jest.fn(async () => JSON.stringify({
    version: '1.1.6', channel: 'beta', status: 'Consulta concluída.',
  })),
  changeTesterAccount: jest.fn(async () => JSON.stringify({
    version: '1.1.6', channel: 'beta', status: 'Consulta concluída.',
    needsTesterSignIn: false,
  })),
  enterBackground: jest.fn(async () => {}),
  scheduleLockScreenTest: jest.fn(async () => {}),
  showAlert: jest.fn(async json => {
    active = json;
  }),
  showMonitoringNotice: jest.fn(async () => true),
  getAutomaticAlertsOptIn: jest.fn(async () => false),
  setAutomaticAlertsOptIn: jest.fn(async () => {}),
  getActiveAlert: jest.fn(async () => active),
  acknowledge: jest.fn(async () => {
    active = null;
  }),
  getCapabilities: jest.fn(async () => ({
    overlay: true,
    battery: true,
    fullScreen: true,
    notifications: true,
    alarmAllowed: true,
  })),
  openSettings: jest.fn(async () => {}),
  getSetupStage: jest.fn(async () => setupStage),
  setSetupStage: jest.fn(async stage => {
    setupStage = stage;
  }),
};
beforeEach(() => {
  AppState.currentState = 'active';
  active = null;
  setupStage = 5;
  jest.clearAllMocks();
});
