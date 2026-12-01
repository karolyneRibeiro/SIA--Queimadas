import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  AppState,
  Button,
  PermissionsAndroid,
  Platform,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import {
  getMessaging,
  getToken,
  onMessage,
  onTokenRefresh,
} from '@react-native-firebase/messaging';
import AlertScreen from './src/AlertScreen';
import { EmergencyAlert } from './src/alerts';
import { reportAlertReceipt } from './src/alertReceipt';
import { registerDevice, retryAutomaticAlertsOptInSync,
  saveAutomaticAlertsOptIn } from './src/deviceRegistration';
import { captureDeviceLocation } from './src/deviceLocation';
import {
  acknowledgeAlert,
  Capabilities,
  checkForUpdates,
  changeTesterAccount,
  getActiveAlert,
  getCapabilities,
  getSetupStage,
  getUpdateInfo,
  getBackgroundLocationStatus,
  getAutomaticAlertsOptIn,
  BackgroundLocationStatus,
  openPermissionSettings,
  receiveAlert,
  enterBackground,
  scheduleLockScreenTest,
  setSetupStage,
  startBackgroundLocation,
  stopBackgroundLocation,
  UpdateInfo,
} from './src/emergency';

function App() {
  const [activeAlert, setActiveAlert] = useState<EmergencyAlert | null>(null);
  const [token, setToken] = useState('');
  const [locationStatus, setLocationStatus] = useState('Localização ainda não registrada.');
  const [backgroundLocation, setBackgroundLocation] = useState<BackgroundLocationStatus | null>(null);
  const [automaticAlertsOptIn, setAutomaticAlertsOptInState] = useState(false);
  const [automaticAlertsStatus, setAutomaticAlertsStatus] = useState('Avisos automáticos desativados.');
  const [registrationStatus, setRegistrationStatus] = useState('Aguardando cadastro automático…');
  const [installationId, setInstallationId] = useState('');
  const [updateInfo, setUpdateInfo] = useState<UpdateInfo | null>(null);
  const [status, setStatus] = useState('Preparando recebimento de alertas…');
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const setupRunning = useRef(false);
  const reportError = useCallback((error: unknown) =>
    setStatus(
      error instanceof Error ? error.message : 'Operação não concluída.',
    ), []);

  const refresh = useCallback(async () => {
    try {
      const [pending, permissions] = await Promise.all([
        getActiveAlert(),
        getCapabilities(),
      ]);
      setActiveAlert(pending);
      setCapabilities(permissions);
    } catch (error) {
      reportError(error);
    }
  }, [reportError]);

  const loadToken = useCallback(async () => {
    try {
      const currentToken = await getToken(getMessaging());
      setToken(currentToken);
      try {
        const uid = await registerDevice(currentToken);
        setInstallationId(uid);
        setRegistrationStatus('Cadastro automático concluído.');
        retryAutomaticAlertsOptInSync().catch(() => {});
      } catch {
        setRegistrationStatus('Cadastro automático pendente. Verifique internet e Firebase Authentication.');
      }
    } catch (error) {
      reportError(error);
    }
  }, [reportError]);

  const updateLocation = useCallback(async (forcePrompt = false) => {
    try {
      const location = await captureDeviceLocation(forcePrompt);
      if (!location) {
        setLocationStatus('Sem nova coordenada. Verifique a permissão e o serviço de localização.');
        return;
      }
      const uid = await registerDevice(await getToken(getMessaging()), location);
      setInstallationId(uid);
      setRegistrationStatus('Cadastro automático atualizado.');
      setLocationStatus('Última coordenada enviada ao painel.');
    } catch {
      setLocationStatus('Não foi possível registrar a localização. Tente novamente com internet.');
    }
  }, []);

  const refreshBackgroundLocation = useCallback(async () => {
    try {
      setBackgroundLocation(await getBackgroundLocationStatus());
    } catch (error) {
      reportError(error);
    }
  }, [reportError]);

  const refreshAutomaticAlertsOptIn = useCallback(async () => {
    try {
      setAutomaticAlertsOptInState(await getAutomaticAlertsOptIn());
    } catch (error) {
      reportError(error);
    }
  }, [reportError]);

  const changeAutomaticAlertsOptIn = async (enabled: boolean) => {
    try {
      await saveAutomaticAlertsOptIn(enabled);
      setAutomaticAlertsOptInState(enabled);
      setAutomaticAlertsStatus(enabled
        ? 'Avisos automáticos ativados para esta instalação.'
        : 'Avisos automáticos desativados.');
    } catch {
      if (!enabled) setAutomaticAlertsOptInState(false);
      setAutomaticAlertsStatus(enabled
        ? 'Não foi possível ativar. Confira a internet e tente novamente.'
        : 'Desativado neste aparelho; sincronização com a central pendente.');
    }
  };

  const enableBackgroundLocation = async () => {
    try {
      await captureDeviceLocation(true);
      let state = await getBackgroundLocationStatus();
      if (!state.permitted && Platform.Version === 29) {
        await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.ACCESS_BACKGROUND_LOCATION);
        state = await getBackgroundLocationStatus();
      }
      if (!state.permitted) {
        Alert.alert(
          'Localização em segundo plano',
          'Para atualizar a posição com o app fechado, abra as permissões de localização e escolha “Permitir o tempo todo”. Você pode desativar o envio aqui quando quiser.',
          [
            { text: 'Agora não', style: 'cancel' },
            { text: 'Abrir permissões', onPress: () => { openPermissionSettings('backgroundLocation').catch(reportError); } },
          ],
        );
        return;
      }
      await startBackgroundLocation();
      await refreshBackgroundLocation();
    } catch (error) {
      reportError(error);
    }
  };

  const disableBackgroundLocation = async () => {
    try {
      await stopBackgroundLocation();
      await refreshBackgroundLocation();
    } catch (error) {
      reportError(error);
    }
  };

  const refreshUpdateInfo = useCallback(async () => {
    try {
      setUpdateInfo(await getUpdateInfo());
    } catch (error) {
      reportError(error);
    }
  }, [reportError]);

  const advanceSetup = useCallback(async () => {
    if (setupRunning.current || Platform.OS !== 'android') return;
    setupRunning.current = true;
    try {
      if (await getActiveAlert()) return;
      let stage = await getSetupStage();
      let permissions = await getCapabilities();
      setCapabilities(permissions);

      if (stage <= 1) {
        if (stage === 0) await setSetupStage(1);
        if (!permissions.notifications && Number(Platform.Version) >= 33) {
          setStatus('Autorize as notificações para receber os alertas.');
          await PermissionsAndroid.request(
            PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS,
          );
        }
        await setSetupStage(2);
        stage = 2;
        permissions = await getCapabilities();
        setCapabilities(permissions);
      }

      const openNext = async (kind: string, current: number) => {
        await setSetupStage(current + 1);
        try {
          await openPermissionSettings(kind);
        } catch (error) {
          await setSetupStage(current);
          throw error;
        }
      };

      if (stage === 2) {
        if (!permissions.overlay) {
          setStatus('Na lista do Android, selecione SIA-Queimadas e permita sobreposição. Se o controle estiver cinza, abra Informações do aplicativo e use ⋮ > Permitir configurações restritas.');
          await openNext('overlay', 2);
          return;
        }
        await setSetupStage(3);
        stage = 3;
      }
      if (!permissions.overlay) {
        setStatus('Sobreposição pendente. Toque em Permitir sobre outros aplicativos e selecione SIA-Queimadas. Se o controle estiver cinza, abra Informações do aplicativo e use ⋮ > Permitir configurações restritas.');
        return;
      }
      if (stage === 3) {
        if (!permissions.fullScreen) {
          setStatus('Autorize a tela cheia e volte ao aplicativo.');
          await openNext('fullscreen', 3);
          return;
        }
        await setSetupStage(4);
        stage = 4;
      }
      if (!permissions.fullScreen) {
        setStatus('Tela cheia pendente. Toque em Configurar tela cheia e autorize SIA-Queimadas nas configurações do Android.');
        return;
      }
      if (stage === 4) {
        if (!permissions.battery) {
          setStatus('Desative a restrição de bateria e volte ao aplicativo.');
          await openNext('battery', 4);
          return;
        }
        await setSetupStage(5);
      }
      setStatus('Permissões de alerta verificadas.');
      await refresh();
      await updateLocation();
    } catch (error) {
      reportError(error);
    } finally {
      setupRunning.current = false;
    }
  }, [refresh, reportError, updateLocation]);

  useEffect(() => {
    if (Platform.OS !== 'android') {
      setStatus('Este protótipo de alertas atende somente Android.');
      return;
    }
    refresh();
    loadToken();
    refreshBackgroundLocation();
    refreshAutomaticAlertsOptIn();
    refreshUpdateInfo();
    advanceSetup();
    const messaging = getMessaging();
    const unsubscribeMessage = onMessage(messaging, async message => {
      try {
        const background = AppState.currentState !== 'active';
        await receiveAlert(message.data, background, message.messageId);
        if (!background) await refresh();
      } catch (error) {
        reportError(error);
      }
    });
    const unsubscribeToken = onTokenRefresh(messaging, refreshedToken => {
      setToken(refreshedToken);
      registerDevice(refreshedToken)
        .then(uid => {
          setInstallationId(uid);
          setRegistrationStatus('Cadastro automático atualizado.');
        })
        .catch(() => setRegistrationStatus('Token renovado; cadastro automático pendente. Abra com internet para tentar novamente.'));
    });
    const subscription = AppState.addEventListener('change', state => {
      if (state === 'active') {
        refresh();
        advanceSetup();
        loadToken();
        refreshBackgroundLocation();
        refreshAutomaticAlertsOptIn();
        refreshUpdateInfo();
      }
    });
    return () => {
      unsubscribeMessage();
      unsubscribeToken();
      subscription.remove();
    };
  }, [advanceSetup, loadToken, refresh, refreshBackgroundLocation,
      refreshAutomaticAlertsOptIn, refreshUpdateInfo, reportError]);

  const retryUpdate = async () => {
    try {
      setUpdateInfo(await checkForUpdates());
    } catch (error) {
      reportError(error);
    }
  };

  const retryTesterSignIn = async () => {
    try {
      setUpdateInfo(await changeTesterAccount());
    } catch (error) {
      reportError(error);
    }
  };

  const requestNotifications = async () => {
    try {
      if (Platform.OS === 'android' && Number(Platform.Version) >= 33) {
        const granted = await PermissionsAndroid.request(
          PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS,
        );
        setStatus(
          granted === PermissionsAndroid.RESULTS.GRANTED
            ? 'Notificações autorizadas.'
            : 'Notificações não autorizadas. Habilite-as nas configurações do Android.',
        );
      }
      await refresh();
    } catch (error) {
      reportError(error);
    }
  };

  const settings = async (kind: string) => {
    try {
      await openPermissionSettings(kind);
    } catch (error) {
      reportError(error);
    }
  };

  const testAlert = (type: 'populacao' | 'servicos') => {
    Alert.alert(
      'Teste com sirene',
      'Este teste reproduz uma sirene no volume de alarme máximo. Toque em OK na tela de alerta para encerrar.',
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Iniciar teste',
          onPress: async () => {
            try {
              await receiveAlert(
                {
                  tipo_alerta: type,
                  nivel_perigo: 'alto',
                  instrucao:
                    'SIMULAÇÃO — alerta de teste. Nenhuma ocorrência real.',
                  coordenadas: '-23.5505, -46.6333',
                },
                false,
              );
              await refresh();
            } catch (error) {
              reportError(error);
            }
          },
        },
      ],
    );
  };

  const waitInBackground = async () => {
    try {
      const current = await getCapabilities();
      setCapabilities(current);
      if (!token || !current.notifications || !current.fullScreen || !current.overlay) {
        setStatus(
          'Aguarde o token e autorize notificações, tela cheia e sobreposição antes de continuar. A sobreposição mostra o alerta na tela desbloqueada.',
        );
        return;
      }
      await enterBackground();
    } catch (error) {
      reportError(error);
    }
  };

  const testLocked = (type: 'populacao' | 'servicos') => {
    Alert.alert(
      'Teste com tela bloqueada',
      'O aplicativo sairá da tela. Bloqueie o celular: em 10 segundos um alerta LOCAL acionará a sirene. Não há envio pelo Firebase. Confirme OK para encerrar.',
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Programar teste',
          onPress: async () => {
            try {
              await scheduleLockScreenTest(type);
              await enterBackground();
            } catch (error) {
              reportError(error);
            }
          },
        },
      ],
    );
  };

  const requiredReady = !!token && !!capabilities?.notifications &&
    !!capabilities?.overlay && !!capabilities?.fullScreen;
  const readiness = !capabilities
    ? 'Verificando permissões do aparelho…'
    : !requiredReady
      ? 'Configuração pendente: autorize notificações, sobreposição e tela cheia e aguarde o token.'
      : capabilities.battery
        ? 'Tudo pronto no aparelho: permissões autorizadas e token disponível.'
        : 'Alertas habilitados. Recomenda-se liberar a restrição de bateria.';

  return (
    <SafeAreaProvider>
      <SafeAreaView style={styles.safeArea}>
        <StatusBar barStyle="light-content" />
        {activeAlert ? (
          <AlertScreen
            alert={activeAlert}
            onAcknowledge={async () => {
              await acknowledgeAlert();
              try {
                await reportAlertReceipt(activeAlert.receipt_id, 'acknowledged');
              } catch (error) {
                console.warn('Confirmação de leitura pendente:', error);
              }
              setActiveAlert(null);
              setStatus('Leitura confirmada. Aguardando próximos alertas.');
            }}
          />
        ) : (
          <ScrollView contentContainerStyle={styles.container}>
            <Text style={styles.title}>SIA-Queimadas</Text>
            <Text style={styles.text}>
              Protótipo de alertas de emergência · Android
            </Text>
            <Text accessibilityRole="alert" style={styles.text}>
              {status}
            </Text>
            <Text accessibilityRole="alert" style={styles.readiness}>
              {readiness}
            </Text>
            <Button
              title="Aguardar em segundo plano"
              onPress={waitInBackground}
            />
            <Text style={styles.text}>
              Após configurar, você pode sair desta tela. O aplicativo apresenta
              a interface somente quando há um alerta. Não use Forçar parada.
            </Text>
            <View style={styles.card}>
              <Text style={styles.heading}>Preparar o aparelho</Text>
              <Text style={styles.text}>
                Notificações:{' '}
                {capabilities?.notifications ? 'autorizadas' : 'verificar'}
              </Text>
              <Button
                title="Autorizar notificações"
                onPress={requestNotifications}
              />
              <Text style={styles.text}>
                Sobreposição:{' '}
                {capabilities?.overlay ? 'autorizada' : 'não autorizada'}
              </Text>
              <Button
                title="Permitir sobre outros aplicativos"
                onPress={() => settings('overlay')}
              />
              {!capabilities?.overlay && (
                <>
                  <Text style={styles.text}>
                    Na lista do Android, selecione SIA-Queimadas e ative a
                    sobreposição. Se o controle estiver cinza, abra Informações
                    do aplicativo, toque em ⋮ e escolha Permitir configurações
                    restritas. Depois volte à sobreposição e autorize-a.
                  </Text>
                  <Button
                    title="Abrir informações do aplicativo"
                    onPress={() => settings('app')}
                  />
                </>
              )}
              <Text style={styles.text}>
                Bateria sem restrição: {capabilities?.battery ? 'sim' : 'não'}
              </Text>
              <Button
                title="Configurar bateria"
                onPress={() => settings('battery')}
              />
              <Text style={styles.text}>
                Tela cheia:{' '}
                {capabilities?.fullScreen ? 'autorizada' : 'verificar'}
              </Text>
              <Button
                title="Configurar tela cheia"
                onPress={() => settings('fullscreen')}
              />
              {!capabilities?.fullScreen && (
                <Text style={styles.text}>
                  Autorize SIA-Queimadas para abrir alertas em tela cheia.
                  Volte ao aplicativo e confira se aparece “autorizada”.
                </Text>
              )}
            </View>
            <View style={styles.card}>
              <Text style={styles.heading}>Atualizações</Text>
              <Text style={styles.text}>
                {updateInfo
                  ? `Versão ${updateInfo.version} · canal ${updateInfo.channel}`
                  : 'Identificando versão instalada…'}
              </Text>
              <Text style={styles.text}>
                {updateInfo?.status || 'Aguardando diagnóstico da atualização.'}
              </Text>
              {updateInfo?.channel === 'beta' && (
                <Button title="Verificar atualizações" onPress={retryUpdate} />
              )}
              {updateInfo?.channel === 'beta' && updateInfo.needsTesterSignIn && (
                <Button title="Trocar conta de testador" onPress={retryTesterSignIn} />
              )}
            </View>
            <View style={styles.card}>
              <Text style={styles.heading}>Conectar ao controlador</Text>
              <Text style={styles.text}>{registrationStatus}</Text>
              <Text style={styles.text}>{locationStatus}</Text>
              <Text style={styles.text}>
                Com sua permissão, a posição é enviada à central ao abrir o aplicativo.
                Você também pode ativar atualizações periódicas com o app fechado.
              </Text>
              <Button title="Atualizar localização" onPress={() => updateLocation(true)} />
              <Text style={styles.text}>
                Avisos automáticos informam possíveis focos detectados por satélite perto
                da última localização enviada. Não confirmam incêndio nem acionam a sirene.
                Você pode desativá-los quando quiser.
              </Text>
              <Text style={styles.text}>{automaticAlertsStatus}</Text>
              {automaticAlertsOptIn ? (
                <Button title="Desativar avisos automáticos"
                  onPress={() => changeAutomaticAlertsOptIn(false)} />
              ) : (
                <Button title="Aceitar avisos automáticos"
                  onPress={() => changeAutomaticAlertsOptIn(true)} />
              )}
              <Text style={styles.text}>
                {backgroundLocation?.enabled
                  ? backgroundLocation.permitted
                    ? 'Localização em segundo plano ativa. O Android tenta enviar uma nova posição a cada 15 minutos; pode atrasar para economizar bateria.'
                    : 'Localização em segundo plano pausada: autorize “Permitir o tempo todo”.'
                  : 'Localização em segundo plano desativada.'}
              </Text>
              {!!backgroundLocation?.lastUploadAtMs && (
                <Text style={styles.text}>
                  Último envio em segundo plano: {new Date(backgroundLocation.lastUploadAtMs).toLocaleString('pt-BR')}
                </Text>
              )}
              <Button title="Ativar localização em segundo plano" onPress={enableBackgroundLocation} />
              {backgroundLocation?.enabled && (
                <>
                  <Text style={styles.text}>Ao desativar, novas coletas param. Um envio já iniciado pode terminar.</Text>
                  <Button title="Desativar localização em segundo plano" onPress={disableBackgroundLocation} />
                </>
              )}
              {!!installationId && <Text style={styles.text}>Instalação: {installationId.slice(0, 10)}</Text>}
              <Text style={styles.text}>
                Este aparelho se cadastra automaticamente ao abrir com internet.
                O token abaixo serve para cadastro manual de contingência; não o publique.
              </Text>
              <Text selectable style={styles.token}>
                {token || 'Token ainda não disponível.'}
              </Text>
              <Button title="Atualizar token" onPress={loadToken} />
            </View>
            <View style={styles.card}>
              <Text style={styles.heading}>Testes locais</Text>
              <Text style={styles.text}>
                Validam a tela e a sirene neste aparelho. A entrega pelo
                Firebase precisa de um teste separado.
              </Text>
              <Button
                title="Testar aviso informativo (SIMULAÇÃO)"
                onPress={() => {
                  receiveAlert({ tipo_alerta: 'populacao', nivel_perigo: 'simulação',
                    instrucao: 'SIMULAÇÃO DE TESTE. Nenhum incêndio confirmado.',
                    alerta_automatico: '1', simulacao: '1' }, false)
                    .catch(reportError);
                }}
              />
              <Button
                title="Testar população"
                onPress={() => testAlert('populacao')}
              />
              <Button
                title="Testar serviços"
                onPress={() => testAlert('servicos')}
              />
              <Button
                title="Testar tela bloqueada: população"
                onPress={() => testLocked('populacao')}
              />
              <Button
                title="Testar tela bloqueada: serviços"
                onPress={() => testLocked('servicos')}
              />
            </View>
          </ScrollView>
        )}
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: '#07141d' },
  container: { padding: 20 },
  title: { fontSize: 28, fontWeight: '700', color: '#fff' },
  heading: { fontSize: 20, fontWeight: '700', color: '#fff', marginBottom: 12 },
  text: { color: '#dfeef6', marginVertical: 12, lineHeight: 22 },
  readiness: { color: '#8ae6d3', fontWeight: '700', marginVertical: 12 },
  card: {
    backgroundColor: '#122634',
    borderRadius: 14,
    padding: 16,
    marginTop: 16,
  },
  token: { color: '#8ae6d3', fontSize: 13, marginBottom: 12 },
});

export default App;
