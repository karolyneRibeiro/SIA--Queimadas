import { AppRegistry } from 'react-native';
import {
  getMessaging,
  setBackgroundMessageHandler,
} from '@react-native-firebase/messaging';
import { receiveAlert } from './src/emergency';
import App from './App';
import { name as appName } from './app.json';

setBackgroundMessageHandler(getMessaging(), async message => {
  try {
    await receiveAlert(message.data, true, message.messageId);
  } catch (error) {
    console.warn(
      'Alerta não apresentado:',
      error instanceof Error ? error.message : 'Falha desconhecida',
    );
  }
});

AppRegistry.registerComponent(appName, () => App);
