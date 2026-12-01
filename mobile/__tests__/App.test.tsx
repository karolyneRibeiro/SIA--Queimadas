import React from 'react';
import Renderer, { act } from 'react-test-renderer';
import {
  Alert,
  AppState,
  BackHandler,
  Button,
  Linking,
  NativeModules,
  PermissionsAndroid,
  Platform,
} from 'react-native';
import { onMessage, onTokenRefresh } from '@react-native-firebase/messaging';
import { setDoc } from '@react-native-firebase/firestore';
import App from '../App';
import AlertScreen from '../src/AlertScreen';

const population = {
  tipo_alerta: 'populacao' as const,
  nivel_perigo: 'alto',
  instrucao: 'Evacue a área',
};
let tree: Renderer.ReactTestRenderer;

test('aguarda em segundo plano sem manter uma interface aberta', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  const button = tree.root
    .findAllByType(Button)
    .find(item => item.props.title === 'Aguardar em segundo plano')!;
  await act(async () => {
    await button.props.onPress();
  });
  expect(NativeModules.EmergencyAlerts.enterBackground).toHaveBeenCalledTimes(
    1,
  );
});

test('só ativa envio periódico após permissão explícita e permite desativar', async () => {
  const originalVersion = Platform.Version;
  Object.defineProperty(Platform, 'Version', { configurable: true, value: 35 });
  let state = { enabled: false, permitted: false, lastUploadAtMs: 0 };
  NativeModules.EmergencyAlerts.getBackgroundLocationStatus.mockImplementation(async () => state);
  const dialog = jest.spyOn(Alert, 'alert');
  try {
    await act(async () => { tree = Renderer.create(<App />); });
    expect(NativeModules.EmergencyAlerts.startBackgroundLocation).not.toHaveBeenCalled();
    const activate = () => tree.root.findAllByType(Button)
      .find(item => item.props.title === 'Ativar localização em segundo plano')!;
    await act(async () => { await activate().props.onPress(); });
    expect(NativeModules.EmergencyAlerts.startBackgroundLocation).not.toHaveBeenCalled();
    expect(dialog).toHaveBeenCalledWith(
      'Localização em segundo plano', expect.any(String), expect.any(Array),
    );
    await act(async () => {
      await dialog.mock.calls[0][2]!.find(item => item.text === 'Abrir permissões')!.onPress!();
    });
    expect(NativeModules.EmergencyAlerts.openSettings).toHaveBeenCalledWith('backgroundLocation');
    state = { enabled: true, permitted: true, lastUploadAtMs: 0 };
    await act(async () => { await activate().props.onPress(); });
    expect(NativeModules.EmergencyAlerts.startBackgroundLocation).toHaveBeenCalledTimes(1);
    const deactivate = tree.root.findAllByType(Button)
      .find(item => item.props.title === 'Desativar localização em segundo plano')!;
    state = { enabled: false, permitted: true, lastUploadAtMs: 0 };
    await act(async () => { await deactivate.props.onPress(); });
    expect(NativeModules.EmergencyAlerts.stopBackgroundLocation).toHaveBeenCalledTimes(1);
  } finally {
    Object.defineProperty(Platform, 'Version', { configurable: true, value: originalVersion });
    NativeModules.EmergencyAlerts.getBackgroundLocationStatus.mockImplementation(
      async () => ({ enabled: false, permitted: false, lastUploadAtMs: 0 }),
    );
  }
});

test('mostra o canal instalado e permite verificar atualizações manualmente', async () => {
  await act(async () => { tree = Renderer.create(<App />); });
  expect(JSON.stringify(tree.toJSON())).toContain('canal beta');
  const button = tree.root.findAllByType(Button)
    .find(item => item.props.title === 'Verificar atualizações')!;
  await act(async () => { await button.props.onPress(); });
  expect(NativeModules.EmergencyAlerts.checkForUpdates).toHaveBeenCalledTimes(1);
  expect(JSON.stringify(tree.toJSON())).toContain('Consulta concluída.');
});

test('oferece troca de conta quando o Firebase recusa o testador', async () => {
  NativeModules.EmergencyAlerts.getUpdateInfo.mockResolvedValueOnce(JSON.stringify({
    version: '1.1.7', channel: 'beta', status: 'Conta de testador sem acesso.',
    needsTesterSignIn: true,
  }));
  await act(async () => { tree = Renderer.create(<App />); });
  const button = tree.root.findAllByType(Button)
    .find(item => item.props.title === 'Trocar conta de testador')!;
  expect(button).toBeDefined();
  await act(async () => { await button.props.onPress(); });
  expect(NativeModules.EmergencyAlerts.changeTesterAccount).toHaveBeenCalledTimes(1);
  expect(JSON.stringify(tree.toJSON())).toContain('Consulta concluída.');
});

test('na primeira abertura solicita notificações e conduz à sobreposição', async () => {
  const originalVersion = Platform.Version;
  Object.defineProperty(Platform, 'Version', { configurable: true, value: 34 });
  const request = jest.spyOn(PermissionsAndroid, 'request')
    .mockResolvedValue(PermissionsAndroid.RESULTS.GRANTED);
  NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(async () => ({
    overlay: false,
    battery: false,
    fullScreen: false,
    notifications: false,
    alarmAllowed: true,
  }));
  await NativeModules.EmergencyAlerts.setSetupStage(0);
  try {
    await act(async () => {
      tree = Renderer.create(<App />);
    });
    expect(request).toHaveBeenCalledWith(
      PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS,
    );
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenCalledWith('overlay');
    expect(JSON.stringify(tree.toJSON())).toContain('Configuração pendente');
    expect(JSON.stringify(tree.toJSON())).toContain('Permitir configurações restritas');
    const appInfo = tree.root.findAllByType(Button)
      .find(item => item.props.title === 'Abrir informações do aplicativo')!;
    await act(async () => { await appInfo.props.onPress(); });
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenLastCalledWith('app');
  } finally {
    Object.defineProperty(Platform, 'Version', {
      configurable: true,
      value: originalVersion,
    });
    NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(async () => ({
      overlay: true,
      battery: true,
      fullScreen: true,
      notifications: true,
      alarmAllowed: true,
    }));
  }
});

test('ao voltar das configurações segue para tela cheia e bateria', async () => {
  let permissions = {
    overlay: false,
    battery: false,
    fullScreen: false,
    notifications: true,
    alarmAllowed: true,
  };
  NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(
    async () => permissions,
  );
  await NativeModules.EmergencyAlerts.setSetupStage(0);
  try {
    await act(async () => {
      tree = Renderer.create(<App />);
    });
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenLastCalledWith('overlay');

    const onAppState = jest.mocked(AppState.addEventListener).mock.calls[0][1];
    permissions = { ...permissions, overlay: true };
    await act(async () => onAppState('active'));
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenLastCalledWith('fullscreen');

    permissions = { ...permissions, fullScreen: true };
    await act(async () => onAppState('active'));
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenLastCalledWith('battery');

    permissions = { ...permissions, battery: true };
    await act(async () => onAppState('active'));
    expect(JSON.stringify(tree.toJSON())).toContain('Tudo pronto no aparelho');
  } finally {
    NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(async () => ({
      overlay: true,
      battery: true,
      fullScreen: true,
      notifications: true,
      alarmAllowed: true,
    }));
  }
});

test('não ignora permissões negadas depois de visitar as configurações', async () => {
  let permissions = {
    overlay: false,
    battery: true,
    fullScreen: false,
    notifications: true,
    alarmAllowed: true,
  };
  NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(
    async () => permissions,
  );
  await NativeModules.EmergencyAlerts.setSetupStage(5);
  try {
    await act(async () => { tree = Renderer.create(<App />); });
    expect(JSON.stringify(tree.toJSON())).toContain('Sobreposição pendente');
    expect(NativeModules.EmergencyAlerts.openSettings).not.toHaveBeenCalled();

    const onAppState = jest.mocked(AppState.addEventListener).mock.calls[0][1];
    permissions = { ...permissions, overlay: true };
    await act(async () => onAppState('active'));
    expect(JSON.stringify(tree.toJSON())).toContain('Tela cheia pendente');
    expect(NativeModules.EmergencyAlerts.openSettings).not.toHaveBeenCalled();

    permissions = { ...permissions, fullScreen: true };
    await act(async () => onAppState('active'));
    expect(JSON.stringify(tree.toJSON())).toContain('Tudo pronto no aparelho');
  } finally {
    NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(async () => ({
      overlay: true,
      battery: true,
      fullScreen: true,
      notifications: true,
      alarmAllowed: true,
    }));
  }
});

test('não avança de etapa quando o usuário volta sem conceder a permissão', async () => {
  let permissions = {
    overlay: false,
    battery: false,
    fullScreen: false,
    notifications: true,
    alarmAllowed: true,
  };
  NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(
    async () => permissions,
  );
  await NativeModules.EmergencyAlerts.setSetupStage(2);
  try {
    await act(async () => { tree = Renderer.create(<App />); });
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenLastCalledWith('overlay');

    const onAppState = jest.mocked(AppState.addEventListener).mock.calls[0][1];
    await act(async () => onAppState('active'));
    expect(NativeModules.EmergencyAlerts.openSettings).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(tree.toJSON())).toContain('Sobreposição pendente');

    permissions = { ...permissions, overlay: true };
    await act(async () => onAppState('active'));
    expect(NativeModules.EmergencyAlerts.openSettings)
      .toHaveBeenLastCalledWith('fullscreen');

    await act(async () => onAppState('active'));
    expect(NativeModules.EmergencyAlerts.openSettings).toHaveBeenCalledTimes(2);
    expect(JSON.stringify(tree.toJSON())).toContain('Tela cheia pendente');
  } finally {
    NativeModules.EmergencyAlerts.getCapabilities.mockImplementation(async () => ({
      overlay: true,
      battery: true,
      fullScreen: true,
      notifications: true,
      alarmAllowed: true,
    }));
  }
});

test('confirma quando token e permissões estão prontos', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  expect(JSON.stringify(tree.toJSON())).toContain(
    'Tudo pronto no aparelho: permissões autorizadas e token disponível.',
  );
});

test('não oculta a configuração quando a sobreposição está desautorizada', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  NativeModules.EmergencyAlerts.getCapabilities.mockResolvedValueOnce({
    overlay: false,
    battery: true,
    fullScreen: true,
    notifications: true,
    alarmAllowed: true,
  });
  const button = tree.root
    .findAllByType(Button)
    .find(item => item.props.title === 'Aguardar em segundo plano')!;
  await act(async () => {
    await button.props.onPress();
  });
  expect(NativeModules.EmergencyAlerts.enterBackground).not.toHaveBeenCalled();
  expect(JSON.stringify(tree.toJSON())).toContain('autorize notificações, tela cheia e sobreposição');
});

test('mensagem recebida após sair da tela usa apresentação de background', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  AppState.currentState = 'background';
  await act(async () => {
    await jest
      .mocked(onMessage)
      .mock.calls[0][1]({ data: population, messageId: 'background-race' });
  });
  expect(NativeModules.EmergencyAlerts.showAlert).toHaveBeenCalledWith(
    JSON.stringify(population),
    true,
    'background-race',
  );
  expect(JSON.stringify(tree.toJSON())).not.toContain('EVACUE A ÁREA');
});

test('teste de bloqueio exige confirmação e agenda antes de ocultar a tela', async () => {
  const dialog = jest.spyOn(Alert, 'alert');
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  const button = tree.root
    .findAllByType(Button)
    .find(item => item.props.title === 'Testar tela bloqueada: população')!;
  await act(async () => {
    button.props.onPress();
  });
  expect(
    NativeModules.EmergencyAlerts.scheduleLockScreenTest,
  ).not.toHaveBeenCalled();
  const confirm = dialog.mock.calls[0][2]!.find(
    item => item.text === 'Programar teste',
  )!;
  await act(async () => {
    await confirm.onPress!();
  });
  expect(
    NativeModules.EmergencyAlerts.scheduleLockScreenTest,
  ).toHaveBeenCalledWith('populacao');
  expect(
    NativeModules.EmergencyAlerts.scheduleLockScreenTest.mock
      .invocationCallOrder[0],
  ).toBeLessThan(
    NativeModules.EmergencyAlerts.enterBackground.mock.invocationCallOrder[0],
  );
});

test('falha ao agendar teste mantém configuração acessível', async () => {
  const dialog = jest.spyOn(Alert, 'alert');
  NativeModules.EmergencyAlerts.scheduleLockScreenTest.mockRejectedValueOnce(
    new Error('Autorize tela cheia antes do teste.'),
  );
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  const button = tree.root
    .findAllByType(Button)
    .find(item => item.props.title === 'Testar tela bloqueada: serviços')!;
  await act(async () => {
    button.props.onPress();
  });
  await act(async () => {
    await dialog.mock.calls[0][2]!.find(
      item => item.text === 'Programar teste',
    )!.onPress!();
  });
  expect(NativeModules.EmergencyAlerts.enterBackground).not.toHaveBeenCalled();
  expect(JSON.stringify(tree.toJSON())).toContain(
    'Autorize tela cheia antes do teste.',
  );
});

afterEach(async () => {
  if (tree) {
    await act(async () => tree.unmount());
  }
  jest.restoreAllMocks();
});

test('mensagem FCM mostra tela cidadã; OK encerra sirene e retorna ao início', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  expect(JSON.stringify(tree.toJSON())).toContain('token-de-teste');
  const listener = jest.mocked(onMessage).mock.calls[0][1];
  await act(async () => {
    await listener({ data: population, messageId: 'test-1' });
  });
  expect(JSON.stringify(tree.toJSON())).toContain('EVACUE A ÁREA');
  const button = tree.root
    .findAllByType(Button)
    .find(item => item.props.title === 'OK - CLIENTE')!;
  await act(async () => {
    await button.props.onPress();
  });
  expect(NativeModules.EmergencyAlerts.acknowledge).toHaveBeenCalledTimes(1);
  expect(JSON.stringify(tree.toJSON())).toContain('SIA-Queimadas');
});

test('recupera alerta pendente ao abrir o app', async () => {
  await NativeModules.EmergencyAlerts.showAlert(JSON.stringify(population));
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  expect(JSON.stringify(tree.toJSON())).toContain('EVACUE A ÁREA');
});

test('toque em OK informa leitura para alerta com identificador', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  const receiptId = 'c'.repeat(32);
  const listener = jest.mocked(onMessage).mock.calls[0][1];
  await act(async () => {
    await listener({ data: { ...population, receipt_id: receiptId }, messageId: 'test-ack' });
  });
  const button = tree.root.findAllByType(Button)
    .find(item => item.props.title === 'OK - CLIENTE')!;
  await act(async () => {
    await button.props.onPress();
  });
  expect(setDoc).toHaveBeenLastCalledWith('alert_receipts/' + receiptId, {
    uid: 'uid-de-teste', status: 'acknowledged', updatedAt: 'timestamp-do-servidor',
  });
  const acknowledgedCall = (setDoc as jest.Mock).mock.calls.findIndex(
    call => call[1]?.status === 'acknowledged',
  );
  expect(NativeModules.EmergencyAlerts.acknowledge.mock.invocationCallOrder[0]).toBeLessThan(
    (setDoc as jest.Mock).mock.invocationCallOrder[acknowledgedCall],
  );
});

test('atualiza token quando Firebase o renova', async () => {
  await act(async () => {
    tree = Renderer.create(<App />);
  });
  await act(async () => {
    jest.mocked(onTokenRefresh).mock.calls[0][1]('novo-token');
  });
  expect(JSON.stringify(tree.toJSON())).toContain('novo-token');
});

test('serviços abre rota; falha de mapas é apresentada sem descartar alerta', async () => {
  const open = jest
    .spyOn(Linking, 'openURL')
    .mockRejectedValue(new Error('No maps'));
  await act(async () => {
    tree = Renderer.create(
      <AlertScreen
        alert={{
          ...population,
          tipo_alerta: 'servicos',
          coordenadas: '-23.5505, -46.6333',
        }}
        onAcknowledge={async () => {}}
      />,
    );
  });
  const button = tree.root
    .findAllByType(Button)
    .find(item => item.props.title === 'Abrir Rota')!;
  await act(async () => {
    await button.props.onPress();
  });
  expect(open).toHaveBeenCalledWith(
    'geo:-23.5505,-46.6333?q=-23.5505,-46.6333',
  );
  expect(JSON.stringify(tree.toJSON())).toContain('Não foi possível abrir');
});

test('botão voltar não dispensa alerta; listener é removido ao sair', async () => {
  const remove = jest.fn();
  const back = jest
    .spyOn(BackHandler, 'addEventListener')
    .mockReturnValue({ remove });
  await act(async () => {
    tree = Renderer.create(
      <AlertScreen alert={population} onAcknowledge={async () => {}} />,
    );
  });
  expect(
    back.mock.calls[0][1]({ type: 'hardwareBackPress', timeStamp: 0 }),
  ).toBe(true);
  await act(async () => {
    tree.unmount();
  });
  expect(remove).toHaveBeenCalled();
});
