import { getAuth, signInAnonymously } from '@react-native-firebase/auth';
import {
  doc,
  getFirestore,
  serverTimestamp,
  setDoc,
  updateDoc,
} from '@react-native-firebase/firestore';
import { NativeModules } from 'react-native';
import { DeviceLocation } from './deviceLocation';
import { getAutomaticAlertsOptIn, setAutomaticAlertsOptIn } from './emergency';

type DeviceInfo = { model: string; manufacturer: string; versionName: string; versionCode: number };

/** O UID anônimo identifica esta instalação; o token é atualizado a cada abertura. */
export async function registerDevice(token: string, location?: DeviceLocation | null): Promise<string> {
  const cleanToken = token.trim();
  if (!cleanToken) throw new Error('Token FCM indisponível para cadastro.');
  const info: DeviceInfo = await NativeModules.EmergencyAlerts.getDeviceInfo();
  const auth = getAuth();
  const uid = auth.currentUser?.uid ?? (await signInAnonymously(auth)).user.uid;
  await setDoc(doc(getFirestore(), 'prototype_devices', uid), {
    fcmToken: cleanToken,
    platform: 'android',
    model: info.model,
    manufacturer: info.manufacturer,
    versionName: info.versionName,
    versionCode: info.versionCode,
    lastSeen: serverTimestamp(),
    ...(location ? { lastLocation: location } : {}),
  }, { merge: true });
  return uid;
}

/** Revogar bloqueia o aviso local imediatamente, mesmo sem rede. */
export async function saveAutomaticAlertsOptIn(enabled: boolean): Promise<void> {
  if (!enabled) await setAutomaticAlertsOptIn(false);
  try {
    const auth = getAuth();
    const uid = auth.currentUser?.uid ?? (await signInAnonymously(auth)).user.uid;
    await updateDoc(doc(getFirestore(), 'prototype_devices', uid), {
      autoAlertsOptIn: enabled,
      lastSeen: serverTimestamp(),
    });
  } catch (error) {
    if (enabled) await setAutomaticAlertsOptIn(false);
    throw error;
  }
  if (enabled) await setAutomaticAlertsOptIn(true);
}

/** Reenvia uma revogação que falhou por falta de internet ao abrir o app. */
export async function retryAutomaticAlertsOptInSync(): Promise<void> {
  if (await getAutomaticAlertsOptIn()) return;
  const uid = getAuth().currentUser?.uid;
  if (!uid) return;
  await updateDoc(doc(getFirestore(), 'prototype_devices', uid), {
    autoAlertsOptIn: false,
    lastSeen: serverTimestamp(),
  });
}
