import { getAuth, signInAnonymously } from '@react-native-firebase/auth';
import { doc, getFirestore, serverTimestamp, setDoc } from '@react-native-firebase/firestore';

export async function reportAlertReceipt(
  receiptId: string | undefined,
  status: 'received' | 'acknowledged',
): Promise<void> {
  if (!receiptId || !/^[0-9a-f]{32}$/.test(receiptId)) return;
  const auth = getAuth();
  const uid = auth.currentUser?.uid ?? (await signInAnonymously(auth)).user.uid;
  await setDoc(doc(getFirestore(), 'alert_receipts', receiptId), {
    uid,
    status,
    updatedAt: serverTimestamp(),
  });
}
