import React, { useEffect, useState } from 'react';
import {
  BackHandler,
  Button,
  Linking,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { EmergencyAlert, routeUrl } from './alerts';

export default function AlertScreen({
  alert,
  onAcknowledge,
}: {
  alert: EmergencyAlert;
  onAcknowledge: () => Promise<void>;
}) {
  const [error, setError] = useState('');
  const citizen = alert.tipo_alerta === 'populacao';
  useEffect(() => {
    const subscription = BackHandler.addEventListener(
      'hardwareBackPress',
      () => true,
    );
    return () => subscription.remove();
  }, []);

  const acknowledge = async () => {
    try {
      await onAcknowledge();
    } catch {
      setError('Não foi possível encerrar o alerta. Tente novamente.');
    }
  };
  const openRoute = async () => {
    try {
      await Linking.openURL(routeUrl(alert));
    } catch {
      setError(
        'Não foi possível abrir um aplicativo de mapas. Use as coordenadas abaixo.',
      );
    }
  };

  return (
    <View style={styles.screen}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text accessibilityRole="header" style={styles.title}>
          {citizen ? 'ALERTA DE QUEIMADA' : 'ACIONAMENTO DE RESGATE'}
        </Text>
        <Text style={styles.level}>
          PERIGO: {alert.nivel_perigo.toUpperCase()}
        </Text>
        <Text style={styles.instruction}>
          {citizen ? alert.instrucao.toUpperCase() : alert.instrucao}
        </Text>
        {!citizen && (
          <>
            {alert.received_at !== undefined && (
              <Text style={styles.details}>
                Recebido em {new Date(alert.received_at).toLocaleString('pt-BR')}
              </Text>
            )}
            <Text style={styles.details}>Coordenadas: {alert.coordenadas}</Text>
            <Button title="Abrir Rota" onPress={openRoute} />
          </>
        )}
        {!!error && (
          <Text accessibilityRole="alert" style={styles.details}>
            {error}
          </Text>
        )}
      </ScrollView>
      <Button
        title={citizen ? 'OK - CLIENTE' : 'OK - SERVIÇOS'}
        onPress={acknowledge}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#000', padding: 24 },
  content: { flexGrow: 1, justifyContent: 'center', paddingBottom: 24 },
  title: { color: '#fff', fontSize: 28, fontWeight: '800', marginBottom: 24 },
  level: { color: '#fff', fontSize: 22, marginBottom: 24 },
  instruction: {
    color: '#fff',
    fontSize: 30,
    fontWeight: '700',
    marginBottom: 24,
  },
  details: { color: '#fff', fontSize: 18, marginVertical: 16 },
});
