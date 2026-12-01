export type EmergencyAlert = {
  tipo_alerta: 'populacao' | 'servicos';
  nivel_perigo: string;
  instrucao: string;
  coordenadas?: string;
  received_at?: number;
  receipt_id?: string;
};

export function parseAlert(data: unknown): EmergencyAlert {
  if (!data || typeof data !== 'object') {
    throw new Error('Mensagem sem dados de alerta.');
  }
  const value = data as Record<string, unknown>;
  if (value.tipo_alerta !== 'populacao' && value.tipo_alerta !== 'servicos') {
    throw new Error('Tipo de alerta inválido.');
  }
  if (
    typeof value.nivel_perigo !== 'string' ||
    !value.nivel_perigo.trim() ||
    typeof value.instrucao !== 'string' ||
    !value.instrucao.trim()
  ) {
    throw new Error('O alerta precisa de gravidade e instrução.');
  }
  const alert: EmergencyAlert = {
    tipo_alerta: value.tipo_alerta,
    nivel_perigo: value.nivel_perigo.trim(),
    instrucao: value.instrucao.trim(),
  };
  if (typeof value.received_at === 'number' && Number.isFinite(value.received_at)) {
    alert.received_at = value.received_at;
  }
  if (typeof value.receipt_id === 'string' && /^[0-9a-f]{32}$/.test(value.receipt_id)) {
    alert.receipt_id = value.receipt_id;
  }
  if (alert.tipo_alerta === 'servicos') {
    if (typeof value.coordenadas !== 'string') {
      throw new Error('Coordenadas obrigatórias para serviços.');
    }
    const parts = value.coordenadas.split(',').map(part => part.trim());
    const [latitude, longitude] = parts.map(Number);
    if (
      parts.length !== 2 ||
      parts.some(part => !part) ||
      !Number.isFinite(latitude) ||
      !Number.isFinite(longitude) ||
      Math.abs(latitude) > 90 ||
      Math.abs(longitude) > 180
    ) {
      throw new Error('Coordenadas inválidas.');
    }
    alert.coordenadas = `${latitude}, ${longitude}`;
  }
  return alert;
}

export function routeUrl(alert: EmergencyAlert): string {
  const validated = parseAlert(alert);
  if (!validated.coordenadas) {
    throw new Error('Este alerta não possui rota.');
  }
  const coordinates = validated.coordenadas.replace(/ /g, '');
  return `geo:${coordinates}?q=${coordinates}`;
}
