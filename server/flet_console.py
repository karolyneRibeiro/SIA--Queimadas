"""Painel local para cadastrar aparelhos e enviar alertas de teste por FCM."""

from __future__ import annotations

import asyncio
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import flet as ft
import flet_geolocator as ftg
import flet_map as ftm

from app.alerts import build_alert_data, send_alert_message
from app.alert_history import AlertDispatchRecord, list_dispatch_results, save_dispatch_results
from app.alert_receipts import fetch_alert_receipts
from app.area_selection import select_devices_in_area
from app.automatic_alerts import (ConfirmedFocus, dispatch_planned_alerts,
                                  match_distinct_sensors, plan_alerts)
from app.cloud_monitoring import sync_monitoring_history
from app.device_directory import commercial_model, fetch_cloud_devices, merge_cloud_devices
from app.fire_data import (REGIONS, FireDetection, FirePoint, FireSummary, NasaComparison, detections_csv,
                           fetch_fire_summary, fetch_nasa_comparison, filter_detections,
                           nearby_focus_area, sample_points)
from app.fire_events import (FireEvent, FireEventsSnapshot, event_bounds, event_outlines,
                             fetch_active_events)
from app.focus_weather import fetch_focus_weather
from app.incident_registry import (Incident, list_incidents, register_event,
                                   review_incident)
from app.monitoring_store import (load_fire_events, load_region_weather, load_snapshot,
                                  list_monitoring_history, save_comparison, save_fire_events,
                                  save_region_weather, save_summary)
from app.public_lookup import SearchPlace, nearby_detections, search_brazilian_places
from app.recent_fire_data import (fetch_recent_inpe, fetch_recent_nasa,
                                  save_recent_observations)
from app.weather_data import REGION_LOCATIONS, RegionWeather, fetch_region_weather
from prototype_console import REGISTRY_PATH, load_devices, save_devices


PROFILE_LABELS = {"populacao": "População", "servicos": "Serviços de resgate"}
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
PANEL_BG = "#140f0e"
SIDEBAR_BG = ft.Colors.with_opacity(0.84, "#211816")
CARD_BG = ft.Colors.with_opacity(0.76, "#2b211e")
DEVICE_BG = "#382a25"
ACCENT = "#f47735"
ACCENT_LIGHT = "#ffd0ac"
MUTED = "#e6d8d0"


def format_pt_br_number(value: float | int, decimals: int = 0) -> str:
    return f"{value:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def device_label(item: dict[str, str]) -> str:
    model = item.get("model") or "modelo não informado"
    version = item.get("version_name") or "versão não informada"
    code = item.get("version_code")
    if code:
        version += f" (build {code})"
    return (f"{item['id']} · {item['name']} · {PROFILE_LABELS[item['profile']]} · "
            f"{item['group']} · {model} · {version}")


def device_details(item: dict[str, str]) -> str:
    latitude, longitude = item.get("latitude"), item.get("longitude")
    position = (f"{latitude}, {longitude}" if latitude and longitude else "Ainda não registrada")
    accuracy = item.get("location_accuracy_meters")
    recorded = item.get("location_captured_at")
    return (f"Celular: {item['name']} ({item['id']})\n"
            f"Modelo comercial: {commercial_model(item)}\n"
            f"Código do modelo: {item.get('model') or 'não informado'}\n"
            f"Última coordenada: {position}\n"
            f"Precisão estimada: {accuracy + ' m' if accuracy else 'não informada'}\n"
            f"Coletada em (UTC): {recorded or 'não registrada'}")


def upsert_device(
    devices: list[dict[str, str]], device_id: str, name: str, profile: str,
    group: str, token: str,
) -> list[dict[str, str]]:
    """Valida e devolve uma nova lista; o chamador decide quando persistir."""
    device_id, name, group, token = (value.strip() for value in (device_id, name, group, token))
    if not all((device_id, name, group, token)):
        raise ValueError("Preencha ID, nome, grupo e token FCM.")
    if profile not in PROFILE_LABELS:
        raise ValueError("Selecione um perfil válido.")
    existing = next((item for item in devices if item["id"].casefold() == device_id.casefold()), None)
    if any(item is not existing and item["token"] == token for item in devices):
        raise ValueError("Esse token já pertence a outro celular.")
    record = {**(existing or {}), "id": existing["id"] if existing else device_id, "name": name,
              "profile": profile, "group": group, "token": token}
    return [record if item is existing else item for item in devices] if existing else [*devices, record]


def selected_devices(devices: list[dict[str, str]], selected_ids: set[str]) -> list[dict[str, str]]:
    if not selected_ids:
        raise ValueError("Selecione pelo menos um celular.")
    recipients = [item for item in devices if item["id"] in selected_ids]
    if len(recipients) != len(selected_ids):
        raise ValueError("A seleção mudou. Confira os celulares e tente novamente.")
    return recipients


def dispatch_alert(recipients: list[dict[str, str]], payload: dict[str, str],
                   receipt_ids: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """Envia uma mensagem por aparelho; resultado é aceitação FCM, não entrega."""
    results = []
    for item in recipients:
        try:
            recipient_payload = {**payload, **({"receipt_id": receipt_ids[item["id"]]}
                                             if receipt_ids else {})}
            message_id = send_alert_message(item["token"], recipient_payload)
        except (ValueError, RuntimeError) as exc:
            results.append((item["id"], f"Falha: {exc}"))
        else:
            results.append((item["id"], f"Aceito pelo FCM: {message_id}"))
    return results


def make_main(path: Path = REGISTRY_PATH, *, public_web: bool = False):
    """Cria o callback Flet sem iniciar a janela (útil para testes)."""
    def main(page: ft.Page) -> None:
        closing = False

        def update_page() -> None:
            if closing:
                return
            try:
                task = asyncio.current_task()
            except RuntimeError:
                task = None
            if task is not None and task.cancelling():
                return
            try:
                page.update()
            except RuntimeError as exc:
                if "destroyed session" not in str(exc):
                    raise

        history_db = path.with_name("alert_history.sqlite3")
        monitoring_db = path.with_name("monitoring.sqlite3")
        cloud_history_enabled = os.environ.get("SIA_MONITORING_CLOUD_SYNC") == "1"
        page.title = ("SIA-Queimadas | Monitoramento de incêndios" if public_web else
                      "SIA-Queimadas | Central de alertas")
        page.theme_mode = ft.ThemeMode.DARK
        page.scroll = None
        page.bgcolor = PANEL_BG

        status = ft.Text("", color=ACCENT_LIGHT)
        cloud_status = ft.Text("Buscando aparelhos cadastrados no Firebase...", color=MUTED)
        selection_status = ft.Text("0 celulares selecionados", color=MUTED)
        result = ft.Text("IDs do FCM confirmam aceitação, não entrega no aparelho.", color=MUTED)
        sent_history_status = ft.Text("Nenhum alerta enviado por este painel.", color=MUTED)
        sent_history_page_label = ft.Text("Página 0 de 0", color=MUTED)
        sent_history_table = ft.DataTable(columns=[ft.DataColumn(label) for label in (
            "Horário", "Celular", "Tipo", "Perigo", "Resultado", "No celular", "")], rows=[])
        recent_alerts_body = ft.Column([ft.Text("Nenhum alerta enviado por este painel.", color=MUTED)],
                                       height=105, scroll=ft.ScrollMode.AUTO)
        sent_history_page = 0
        receipt_statuses: dict[str, str] = {}
        alert_type = ft.Dropdown(label="Tipo de alerta", value="populacao", width=280,
                                 options=[ft.DropdownOption(key=k, text=v) for k, v in PROFILE_LABELS.items()])
        danger = ft.TextField(label="Nível de perigo", width=280)
        instruction = ft.TextField(label="Instrução para os celulares", multiline=True, min_lines=2, max_lines=4,
                                   width=580)
        coordinates = ft.TextField(label="Coordenadas: latitude, longitude", width=280, visible=False)
        group_filter = ft.Dropdown(label="Filtrar grupo", value="__all__", width=280)
        device_list = ft.Column(spacing=2)
        selected: set[str] = set()
        devices: list[dict[str, str]] = []
        registry_error = False
        busy = False
        syncing = False

        device_id = ft.TextField(label="ID do celular", width=180)
        device_name = ft.TextField(label="Nome", width=220)
        device_profile = ft.Dropdown(label="Perfil", value="populacao", width=220,
                                     options=[ft.DropdownOption(key=k, text=v) for k, v in PROFILE_LABELS.items()])
        device_group = ft.TextField(label="Grupo", width=220)
        device_token = ft.TextField(label="Token FCM", password=True, can_reveal_password=True, width=580)

        def message(text: str, error: bool = False) -> None:
            status.value = text
            status.color = ft.Colors.RED_300 if error else ACCENT
            update_page()

        def show_sent_details(record: AlertDispatchRecord) -> None:
            details = (f"Horário: {record.sent_at.astimezone().strftime('%d/%m/%Y %H:%M')}\n"
                       f"Celular: {record.recipient_name} ({record.recipient_id})\n"
                       f"Confirmação no app: {receipt_label(record)}\n"
                       f"Tipo: {PROFILE_LABELS.get(record.alert_type, record.alert_type)}\n"
                       f"Perigo: {record.danger_level}\n"
                       f"Instrução: {record.instruction}\n"
                       + (f"Coordenadas: {record.coordinates}\n" if record.coordinates else "")
                       + f"Resultado: {'Aceito pelo FCM' if record.accepted else 'Falha no envio'}")
            page.show_dialog(ft.AlertDialog(
                title=ft.Text("Detalhes do envio"),
                content=ft.Text(details, selectable=True),
                scrollable=True,
                actions=[ft.TextButton("Fechar", on_click=lambda _: page.pop_dialog())],
            ))

        def receipt_label(record: AlertDispatchRecord) -> str:
            if not record.accepted:
                return "Falha no envio"
            if not record.receipt_id or not record.cloud_uid:
                return "Sem vínculo para confirmar"
            return {"received": "Processado pelo app", "acknowledged": "OK no app"}.get(
                receipt_statuses.get(record.receipt_id, ""), "Aguardando confirmação")

        def render_sent_history(reset_page: bool = False) -> None:
            nonlocal sent_history_page
            if reset_page:
                sent_history_page = 0
            try:
                records, count = list_dispatch_results(history_db, offset=sent_history_page * 20)
                if count and not records:
                    sent_history_page = (count - 1) // 20
                    records, count = list_dispatch_results(history_db, offset=sent_history_page * 20)
                recent, _ = list_dispatch_results(history_db, limit=3)
            except (OSError, sqlite3.Error, ValueError) as exc:
                sent_history_status.value = f"Histórico de envios indisponível: {exc}"
                sent_history_table.rows = []
                recent_alerts_body.controls = [ft.Text("Histórico de envios indisponível.", color=MUTED)]
                sent_history_page_label.value = "Página 0 de 0"
                sent_history_previous.disabled = True
                sent_history_next.disabled = True
                update_page()
                return
            sent_history_status.value = f"{count} resultado(s) de envio registrado(s) neste computador."
            sent_history_table.rows = [ft.DataRow(cells=[ft.DataCell(value) for value in (
                record.sent_at.astimezone().strftime("%d/%m/%Y %H:%M"),
                record.recipient_name, PROFILE_LABELS.get(record.alert_type, record.alert_type),
                record.danger_level, "Aceito pelo FCM" if record.accepted else "Falha",
                receipt_label(record),
                ft.TextButton("Ver", on_click=lambda _, item=record: show_sent_details(item)),
            )]) for record in records]
            recent_alerts_body.controls = [ft.Text(
                f"{record.sent_at.astimezone().strftime('%d/%m %H:%M')} · {record.recipient_name} · "
                f"{'Aceito pelo FCM' if record.accepted else 'Falha no envio'}",
                color=MUTED) for record in recent] or [
                    ft.Text("Nenhum alerta enviado por este painel.", color=MUTED)]
            pages = (count + 19) // 20
            sent_history_page_label.value = (f"Página {sent_history_page + 1} de {pages}"
                                             if pages else "Página 0 de 0")
            sent_history_previous.disabled = sent_history_page == 0
            sent_history_next.disabled = sent_history_page + 1 >= pages
            update_page()

        async def refresh_receipts() -> None:
            try:
                records, _ = await asyncio.to_thread(list_dispatch_results, history_db, 20,
                                                     sent_history_page * 20)
                fetched = await asyncio.to_thread(fetch_alert_receipts, records)
            except Exception as exc:  # Firestore pode devolver erros de rede/permissão de vários tipos.
                sent_history_status.value = f"Confirmações indisponíveis: {exc}"
                update_page()
                return
            for record in records:
                receipt_statuses.pop(record.receipt_id, None)
            receipt_statuses.update(fetched)
            render_sent_history()

        def change_sent_history_page(delta: int) -> None:
            nonlocal sent_history_page
            sent_history_page += delta
            render_sent_history()

        sent_history_previous = ft.TextButton("Anterior", disabled=True,
                                              on_click=lambda _: change_sent_history_page(-1))
        sent_history_next = ft.TextButton("Próxima", disabled=True,
                                          on_click=lambda _: change_sent_history_page(1))

        def refresh() -> None:
            nonlocal devices, registry_error
            try:
                devices = load_devices(path)
                registry_error = False
            except ValueError as exc:
                devices = []
                registry_error = True
                message(str(exc), True)
            selected.intersection_update(item["id"] for item in devices)
            groups = sorted({item["group"] for item in devices}, key=str.casefold)
            group_filter.options = [ft.DropdownOption(key="__all__", text="Todos os grupos")] + [
                ft.DropdownOption(key=group, text=group) for group in groups]
            if group_filter.value not in {"__all__", *groups}:
                group_filter.value = "__all__"
            visible = [item for item in devices if group_filter.value == "__all__" or
                       item["group"] == group_filter.value]
            def show_details(item: dict[str, str]) -> None:
                page.show_dialog(ft.AlertDialog(
                    title=ft.Text("Detalhes do celular"),
                    content=ft.Text(device_details(item), selectable=True),
                    scrollable=True,
                    actions=[ft.TextButton("Fechar", on_click=lambda _: page.pop_dialog())],
                ))

            def toggle_selection(event, key: str) -> None:
                if event.control.value:
                    selected.add(key)
                else:
                    selected.discard(key)
                selection_status.value = f"{len(selected)} celulares selecionados"
                update_page()

            selection_status.value = f"{len(selected)} celulares selecionados"
            device_list.controls = [ft.Container(
                content=ft.Row([
                    ft.Checkbox(
                        label=f"Selecionar {item['id']}",
                        value=item["id"] in selected,
                        on_change=lambda e, key=item["id"]: toggle_selection(e, key),
                    ),
                    ft.Column([
                        ft.Text(item["name"], weight=ft.FontWeight.BOLD),
                        ft.Text(f"{item['id']} · {PROFILE_LABELS[item['profile']]} · {item['group']}",
                                color=MUTED),
                        ft.Text(f"{item.get('model') or 'Modelo não informado'} · "
                                + (item.get("version_name") or "Versão não informada")
                                + (f" (build {item['version_code']})" if item.get("version_code") else ""),
                                color=MUTED),
                    ], spacing=2),
                    ft.TextButton("Detalhes", on_click=lambda _, data=item.copy(): show_details(data)),
                ], wrap=True, spacing=12),
                padding=12, bgcolor=DEVICE_BG, border_radius=12,
            ) for item in visible] or [ft.Text("Nenhum celular cadastrado neste grupo.")]
            update_page()

        def select_all(_):
            selected.update(item["id"] for item in devices if group_filter.value == "__all__" or
                            item["group"] == group_filter.value)
            refresh()

        def clear_selection(_):
            selected.clear()
            refresh()

        def save_device(_):
            if registry_error:
                message("Corrija o cadastro local antes de salvar novos celulares.", True)
                return
            try:
                updated = upsert_device(devices, device_id.value, device_name.value,
                                        device_profile.value, device_group.value, device_token.value)
                save_devices(updated, path)
            except (ValueError, OSError) as exc:
                message(str(exc), True)
                return
            device_token.value = ""
            message(f"Celular {device_id.value.strip()} salvo.")
            refresh()

        async def sync_cloud():
            nonlocal syncing
            if syncing or registry_error:
                return
            syncing = True
            try:
                remote = await asyncio.to_thread(fetch_cloud_devices)
                current = load_devices(path)
                merged, added = merge_cloud_devices(current, remote)
                if merged != current:
                    save_devices(merged, path)
                refresh()
                cloud_status.value = (f"Firebase: {len(remote)} instalação(ões) encontrada(s); "
                                      f"{added} celular(es) novo(s).")
            except Exception as exc:  # Cloud SDK pode retornar erros de rede e permissão variados.
                cloud_status.value = f"Cadastro automático indisponível: {exc}"
            finally:
                syncing = False
                update_page()

        async def sync_loop():
            while True:
                await sync_cloud()
                await asyncio.sleep(30)

        def on_type_change(_):
            coordinates.visible = alert_type.value == "servicos"
            update_page()

        def confirm_send(_):
            nonlocal busy
            if busy:
                return
            try:
                recipients = selected_devices(devices, selected)
                payload = build_alert_data(alert_type.value, danger.value, instruction.value,
                                           coordinates.value if alert_type.value == "servicos" else None)
            except ValueError as exc:
                message(str(exc), True)
                return

            # A cópia congela a prévia, mesmo que a seleção mude antes do clique final.
            snapshot = [item.copy() for item in recipients]
            details = "\n".join(f"{item['id']} — {item['name']} ({item['group']})" for item in snapshot)
            preview = (f"Tipo: {PROFILE_LABELS[alert_type.value]}\nPerigo: {payload['nivel_perigo']}\n"
                       f"Instrução: {payload['instrucao']}\n" +
                       (f"Coordenadas: {payload['coordenadas']}\n" if "coordenadas" in payload else "") +
                       f"\nDestinatários ({len(snapshot)}):\n{details}\n\nEnvio real de teste por FCM.")

            receipt_ids = {item["id"]: uuid4().hex for item in snapshot}

            async def send(_):
                nonlocal busy
                if busy:
                    return
                busy = True
                page.pop_dialog()
                message("Enviando alertas...")
                try:
                    responses = await asyncio.to_thread(dispatch_alert, snapshot, payload, receipt_ids)
                    accepted = sum(value.startswith("Aceito") for _, value in responses)
                    result.value = "\n".join(f"{key}: {value}" for key, value in responses)
                    try:
                        await asyncio.to_thread(save_dispatch_results, history_db,
                                                payload, snapshot, responses, None, receipt_ids)
                    except (OSError, sqlite3.Error, ValueError) as exc:
                        message(f"{accepted}/{len(snapshot)} aceito(s) pelo FCM; "
                                f"não foi possível gravar o histórico: {exc}", True)
                    else:
                        render_sent_history(reset_page=True)
                        message(f"{accepted}/{len(snapshot)} aceito(s) pelo FCM; "
                                "confira a chegada nos celulares.", accepted != len(snapshot))
                finally:
                    busy = False

            page.show_dialog(ft.AlertDialog(
                modal=True, title=ft.Text("Confirmar envio"), content=ft.Text(preview, selectable=True),
                scrollable=True,
                actions=[ft.TextButton("Cancelar", on_click=lambda _: page.pop_dialog()),
                         ft.Button("Enviar agora", on_click=send)],
            ))

        def section(title: str, controls: list[ft.Control]) -> ft.Container:
            return ft.Container(
                content=ft.Column([
                    ft.Text(title, size=20, weight=ft.FontWeight.BOLD),
                    *controls,
                ], spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                padding=20, bgcolor=CARD_BG, border_radius=16,
            )

        preparation = section("1. Preparar alerta", [
            ft.Row([alert_type, danger], wrap=True), instruction, coordinates,
        ])
        recipients = section("2. Destinatários", [
            ft.Row([cloud_status, ft.TextButton("Atualizar celulares", on_click=lambda _: page.run_task(sync_cloud))], wrap=True),
            group_filter,
            ft.Row([ft.TextButton("Selecionar todos visíveis", on_click=select_all),
                    ft.TextButton("Limpar seleção", on_click=clear_selection)], wrap=True),
            selection_status, device_list,
        ])
        review = section("3. Revisar e enviar", [
            ft.Text("O envio é real. Confira o tipo, a mensagem e os destinatários antes de confirmar."),
            ft.Button("Revisar e enviar", on_click=confirm_send, bgcolor=ACCENT, color=PANEL_BG),
            status, result,
        ])
        registration = section("Cadastrar ou atualizar celular", [
            ft.Text("Use o token FCM exibido no aplicativo. O token fica somente no cadastro local."),
            ft.Row([device_id, device_name, device_profile], wrap=True),
            device_group, device_token,
            ft.Button("Salvar celular", on_click=save_device, bgcolor=ACCENT, color=PANEL_BG),
        ])
        def metric_card(title: str, icon: ft.Icons, value: ft.Text,
                        caption: str | ft.Text, columns: int = 4) -> ft.Container:
            caption_control = caption if isinstance(caption, ft.Text) else ft.Text(
                caption, color=MUTED, size=12)
            caption_control.max_lines = 3
            caption_control.overflow = ft.TextOverflow.ELLIPSIS
            caption_control.tooltip = caption_control.value
            return ft.Container(
                content=ft.Column([
                    ft.Container(
                        content=ft.Row([
                            ft.Icon(icon, color=ACCENT_LIGHT),
                            ft.Text(title, color=MUTED, expand=True, max_lines=2, tooltip=title,
                                    overflow=ft.TextOverflow.ELLIPSIS),
                        ]),
                        height=48, alignment=ft.Alignment.CENTER_LEFT,
                    ),
                    ft.Container(content=value, height=42,
                                 alignment=ft.Alignment.CENTER_LEFT),
                    caption_control,
                ], spacing=8),
                height=200, padding=18, bgcolor=CARD_BG, border_radius=16,
                col={"xs": 12, "sm": columns},
            )

        fire_count = ft.Text("—", size=30, weight=ft.FontWeight.BOLD)
        weekly_count = ft.Text("—", size=30, weight=ft.FontWeight.BOLD)
        area_value = ft.Text("—", size=30, weight=ft.FontWeight.BOLD)
        area_caption = ft.Text("Clique em um foco INPE no mapa; não é área queimada.",
                               color=MUTED, size=12)
        area_map_status = ft.Text("Clique em um foco INPE para procurar focos próximos.",
                                  color=MUTED, size=12)
        event_count = ft.Text("—", size=30, weight=ft.FontWeight.BOLD)
        event_area = ft.Text("—", size=30, weight=ft.FontWeight.BOLD)
        event_status = ft.Text("INPE Eventos de Fogo · aguardando consulta...", color=MUTED)
        event_list = ft.Column(spacing=6)
        event_map_status = ft.Text("Selecione um evento para ver seu contorno no mapa.",
                                   color=MUTED, size=12)
        source_status = ft.Text("INPE · buscando detecções no Brasil...", color=MUTED)
        updated_at = ft.Text("Última atualização: não disponível", color=MUTED, size=12)
        chart_body = ft.Container(
                content=ft.Column([
                    ft.Icon(ft.Icons.BAR_CHART_OUTLINED, color=ACCENT, size=46),
                    ft.Text("Aguardando dados do INPE", weight=ft.FontWeight.BOLD),
                ], alignment=ft.MainAxisAlignment.CENTER,
                   horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
                height=220, bgcolor=DEVICE_BG, border_radius=12,
            )
        chart = section("Detecções por região", [
            ft.Text("Últimos 7 dias · Brasil · todos os satélites", color=MUTED),
            chart_body,
        ])
        comparison_status = ft.Text("NASA FIRMS · aguardando comparação", color=MUTED, size=12)
        map_comparison_status = ft.Text(comparison_status.value, color=MUTED, size=12)
        inpe_layer = ftm.MarkerLayer(markers=[])
        nasa_layer = ftm.MarkerLayer(markers=[])
        detail_inpe_layer = ftm.MarkerLayer(markers=[])
        detail_nasa_layer = ftm.MarkerLayer(markers=[])
        place_home_layer = ftm.MarkerLayer(markers=[])
        place_detail_layer = ftm.MarkerLayer(markers=[])
        simulation_home_layer = ftm.MarkerLayer(markers=[])
        simulation_detail_layer = ftm.MarkerLayer(markers=[])
        area_layer = ftm.PolygonLayer(polygons=[])
        detail_area_layer = ftm.PolygonLayer(polygons=[])
        event_home_layer = ftm.PolygonLayer(polygons=[])
        event_detail_layer = ftm.PolygonLayer(polygons=[])

        history_data: tuple[FireDetection, ...] = ()
        history_updated_at = None
        place_data_cached = False
        selected_place: SearchPlace | None = None
        place_matches: tuple[SearchPlace, ...] = ()
        place_request_id = 0
        place_input = ft.TextField(label="Cidade ou CEP no Brasil", width=280)
        place_options = ft.Dropdown(label="Local encontrado", width=280, visible=False)
        place_radius = ft.Dropdown(label="Distância", value="25", width=170,
                                   options=[ft.DropdownOption(key=str(km), text=f"Até {km} km")
                                            for km in (10, 25, 50)])
        place_period = ft.Dropdown(label="Período", value="24", width=170,
                                   options=[ft.DropdownOption(key="24", text="Últimas 24 h"),
                                            ft.DropdownOption(key="168", text="Últimos 7 dias")])
        place_status = ft.Text("Busque uma cidade ou CEP, ou use sua localização.", color=MUTED)
        place_results = ft.Column(spacing=4)
        geolocator = ftg.Geolocator() if public_web else None
        if geolocator is not None:
            page.services.append(geolocator)
        history_page = 0
        history_region = ft.Dropdown(label="Região", value="__all__", width=220,
                                     options=[ft.DropdownOption(key="__all__", text="Todas as regiões")]
                                     + [ft.DropdownOption(key=name, text=name) for name in REGIONS])
        history_period = ft.Dropdown(label="Período", value="168", width=180,
                                     options=[ft.DropdownOption(key="24", text="Últimas 24 h"),
                                              ft.DropdownOption(key="168", text="Últimos 7 dias")])
        history_source = ft.Text("Aguardando dados do INPE.", color=MUTED)
        history_count = ft.Text("Nenhuma detecção disponível.", color=MUTED)
        history_page_label = ft.Text("Página 0 de 0", color=MUTED)
        history_table = ft.DataTable(columns=[ft.DataColumn(label) for label in (
            "Data/hora (UTC)", "Região", "Estado", "Satélite", "Latitude", "Longitude")], rows=[])
        history_export_status = ft.Text("", color=MUTED)
        archive_status = ft.Text("Nenhuma consulta anterior salva.", color=MUTED)
        archive_list = ft.Column(spacing=5)
        cloud_history_status = ft.Text(
            "Sincronização cloud habilitada." if cloud_history_enabled else
            "Sincronização cloud desativada. Defina SIA_MONITORING_CLOUD_SYNC=1 para habilitar.",
            color=MUTED)
        file_picker = ft.FilePicker()
        page.services.append(file_picker)

        def selected_history() -> tuple[FireDetection, ...]:
            if history_updated_at is None:
                return ()
            return filter_detections(history_data, history_updated_at,
                                     int(history_period.value),
                                     None if history_region.value == "__all__" else history_region.value)

        def render_history(reset_page: bool = False) -> None:
            nonlocal history_page
            if reset_page:
                history_page = 0
            filtered = selected_history()
            total_pages = (len(filtered) + 19) // 20
            history_page = min(history_page, max(total_pages - 1, 0))
            rows = filtered[history_page * 20:(history_page + 1) * 20]
            history_table.rows = [ft.DataRow(cells=[ft.DataCell(value) for value in (
                item.recorded_at.strftime("%d/%m/%Y %H:%M"), item.region, item.state,
                item.satellite or "—",
                f"{item.latitude:.4f}" if item.latitude is not None else "—",
                f"{item.longitude:.4f}" if item.longitude is not None else "—",
            )]) for item in rows]
            history_count.value = f"{format_pt_br_number(len(filtered))} detecção(ões) no filtro"
            history_page_label.value = f"Página {history_page + 1} de {total_pages}" if total_pages else "Página 0 de 0"
            history_previous.disabled = history_page == 0
            history_next.disabled = history_page + 1 >= total_pages
            history_export.disabled = not filtered
            update_page()

        def render_monitoring_archive() -> None:
            try:
                entries = list_monitoring_history(monitoring_db, limit=20)
            except (OSError, sqlite3.Error, ValueError) as exc:
                archive_status.value = f"Histórico local indisponível: {exc}"
                archive_list.controls = []
                update_page()
                return
            archive_status.value = ("Últimas 20 consultas salvas · somente contagens agregadas."
                                    if entries else "Nenhuma consulta anterior salva.")
            archive_list.controls = [ft.Text(
                f"{entry.updated_at.astimezone().strftime('%d/%m/%Y %H:%M')} · "
                f"24 h: {format_pt_br_number(entry.last_24h)} · "
                f"7 dias: {format_pt_br_number(entry.last_7d)} · "
                f"NASA: {entry.nasa_matches if entry.nasa_matches is not None else 'indisponível'} · "
                f"{'Cloud sincronizada' if entry.cloud_synced_at else 'Apenas local'}",
                color=MUTED, size=12) for entry in entries]
            update_page()

        def change_history_page(delta: int) -> None:
            nonlocal history_page
            history_page += delta
            render_history()

        async def export_history() -> None:
            filtered = selected_history()
            if not filtered:
                return
            try:
                path = await file_picker.save_file(
                    dialog_title="Exportar detecções do INPE", file_name="deteccoes_inpe.csv",
                    file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=["csv"],
                    src_bytes=detections_csv(filtered))
            except (OSError, ValueError, RuntimeError) as exc:
                history_export_status.value = f"Falha ao exportar: {exc}"
            else:
                history_export_status.value = (
                    f"Download CSV solicitado: {len(filtered)} detecção(ões)." if page.web else
                    f"CSV exportado: {len(filtered)} detecção(ões)." if path else
                    "Exportação cancelada.")
            update_page()

        history_region.on_select = lambda _: render_history(reset_page=True)
        history_period.on_select = lambda _: render_history(reset_page=True)
        history_previous = ft.TextButton("Anterior", disabled=True,
                                         on_click=lambda _: change_history_page(-1))
        history_next = ft.TextButton("Próxima", disabled=True,
                                     on_click=lambda _: change_history_page(1))
        history_export = ft.TextButton("Exportar CSV", disabled=True,
                                       on_click=lambda _: page.run_task(export_history))

        def markers(points: tuple[FirePoint, ...], color: str) -> list[ftm.Marker]:
            return [ftm.Marker(
                coordinates=ftm.MapLatitudeLongitude(point.latitude, point.longitude),
                content=ft.Container(width=8, height=8, bgcolor=color, border_radius=4),
                width=8, height=8,
            ) for point in sample_points(points)]

        visible_inpe_points: tuple[FirePoint, ...] = ()
        all_inpe_points: tuple[FirePoint, ...] = ()
        selected_index: int | None = None
        focus_weather_request = 0
        focus_weather_map = ft.Text("Selecione um foco para consultar o clima no local.", color=MUTED, size=12)
        recent_source_status = ft.Text("INPE 10 min / NASA VIIRS · aguardando leituras recentes.",
                                       color=MUTED, size=12)
        automatic_alert_status = ft.Text("Alertas automáticos: aguardando cruzamento das fontes.",
                                         color=MUTED, size=12)
        simulation_map_status = ft.Text("Nenhum foco simulado no mapa.", color=ACCENT_LIGHT, size=12)

        def set_focus_weather_status(value: str) -> None:
            focus_weather_map.value = value
            update_page()

        async def refresh_focus_weather(point: FirePoint, request_id: int) -> None:
            if datetime.now(timezone.utc) - point.recorded_at > timedelta(hours=2):
                if request_id == focus_weather_request:
                    set_focus_weather_status("Detecção com mais de 2 h: clima atual não indica se o fogo continua ativo.")
                return
            try:
                weather = await asyncio.to_thread(fetch_focus_weather, point.latitude, point.longitude)
            except (OSError, ValueError) as exc:
                if request_id == focus_weather_request:
                    set_focus_weather_status(f"Clima no foco indisponível: {exc}")
                return
            if request_id == focus_weather_request:
                set_focus_weather_status(
                    f"Condições meteorológicas no ponto: {weather.spread_conditions} · "
                    f"{weather.temperature_c:.1f} °C · umidade {weather.humidity_pct:.0f}% · "
                    f"vento {weather.wind_kmh:.1f} km/h, direção {weather.wind_direction_degrees:.0f}° · "
                    f"chuva {weather.precipitation_mm:.1f} mm · "
                    f"modelo Open-Meteo {weather.observed_at.astimezone().strftime('%d/%m %H:%M')}. "
                    "Não localiza a frente nem prevê sua velocidade.")

        def inpe_markers() -> list[ftm.Marker]:
            return [ftm.Marker(
                coordinates=ftm.MapLatitudeLongitude(point.latitude, point.longitude),
                content=ft.Container(
                    width=30, height=30, alignment=ft.Alignment.CENTER,
                    content=ft.Container(
                        width=16 if index == selected_index else 12,
                        height=16 if index == selected_index else 12,
                        bgcolor=ft.Colors.WHITE if index == selected_index else ACCENT,
                        border=ft.Border.all(2, ACCENT) if index == selected_index else None,
                        border_radius=8,
                    ),
                    tooltip="Clique para limpar seleção" if index == selected_index else
                            "Clique para calcular área próxima ao foco INPE",
                    on_click=lambda _, selected=index: toggle_focus(selected),
                ),
                width=30, height=30,
            ) for index, point in enumerate(visible_inpe_points)]

        def render_area_selection() -> None:
            result = (nearby_focus_area(visible_inpe_points[selected_index], all_inpe_points)
                      if selected_index is not None else None)
            if result is None:
                area_value.value = "—"
                area_caption.value = ("Sem área delimitável: menos de 3 posições distintas "
                                      "a até 10 km e 6 h deste foco. Não é área queimada."
                                      if selected_index is not None else
                                      "Clique em um foco INPE no mapa; não é área queimada.")
                area_map_status.value = area_caption.value
                polygons = []
            else:
                area_km2, hull, count = result
                area_value.value = format_pt_br_number(area_km2, 1)
                area_caption.value = (f"{count} focos a até 10 km e 6 h · área geométrica aproximada, "
                                      "não área queimada.")
                area_map_status.value = area_caption.value
                coordinates = [ftm.MapLatitudeLongitude(point.latitude, point.longitude)
                               for point in hull]
                polygons = [ftm.PolygonMarker(
                    coordinates=coordinates, color="#33f47735",
                    border_color=ACCENT, border_stroke_width=2,
                )]
            area_layer.polygons = polygons
            detail_area_layer.polygons = ([ftm.PolygonMarker(
                coordinates=coordinates.copy(), color="#33f47735",
                border_color=ACCENT, border_stroke_width=2,
            )] if result is not None else [])
            inpe_layer.markers = inpe_markers()
            detail_inpe_layer.markers = inpe_markers()
            update_page()

        def toggle_focus(index: int) -> None:
            nonlocal selected_index, focus_weather_request
            selected_index = None if selected_index == index else index
            focus_weather_request += 1
            if selected_index is None:
                set_focus_weather_status("Selecione um foco para consultar o clima no local.")
            else:
                set_focus_weather_status("Consultando condições no ponto da detecção...")
                page.run_task(refresh_focus_weather, visible_inpe_points[selected_index], focus_weather_request)
            render_area_selection()

        def clear_focus_selection() -> None:
            nonlocal selected_index, focus_weather_request
            selected_index = None
            focus_weather_request += 1
            set_focus_weather_status("Selecione um foco para consultar o clima no local.")
            render_area_selection()

        fire_syncing = False

        def show_summary(summary: FireSummary, *, cached: bool = False) -> None:
            nonlocal history_data, history_updated_at, visible_inpe_points, all_inpe_points
            nonlocal place_data_cached
            nonlocal selected_index, focus_weather_request
            history_data = summary.detections
            history_updated_at = summary.updated_at
            place_data_cached = cached
            query_time = summary.updated_at.astimezone().strftime("%d/%m/%Y %H:%M")
            history_source.value = ("Fonte: INPE Programa Queimadas · janela móvel de 7 dias · "
                                    "detecções de satélite, não incêndios confirmados · "
                                    + ("última consulta salva em " if cached else "consulta em ")
                                    + query_time)
            render_history(reset_page=True)
            fire_count.value = format_pt_br_number(summary.last_24h)
            weekly_count.value = format_pt_br_number(summary.last_7d)
            source_status.value = ("Dados locais da última consulta · aguardando atualização do INPE"
                                   if cached else
                                   "Fonte: INPE Programa Queimadas · detecções, não incêndios confirmados")
            updated_at.value = (("Última consulta salva: " if cached else "Consulta: ")
                                + query_time + " · dados publicados pelo INPE em UTC")
            maximum = max(summary.by_region.values(), default=0)
            chart_body.content = ft.Column([
                ft.Column([
                    ft.Row([ft.Text(region, expand=True),
                            ft.Text(format_pt_br_number(summary.by_region.get(region, 0)))]),
                    ft.ProgressBar(value=summary.by_region.get(region, 0) / maximum if maximum else 0,
                                   color=ACCENT, bgcolor=CARD_BG),
                ], spacing=3) for region in REGIONS
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=7)
            all_inpe_points = summary.recent_points
            visible_inpe_points = sample_points(all_inpe_points)
            selected_index = None
            focus_weather_request += 1
            set_focus_weather_status("Selecione um foco para consultar o clima no local.")
            render_area_selection()
            if public_web:
                render_place_result()

        def show_comparison(comparison: NasaComparison | None, error: str | None = None,
                            *, cached: bool = False) -> None:
            nasa_points = comparison.matched_points if comparison is not None else ()
            nasa_layer.markers = markers(nasa_points, "#4da6ff")
            detail_nasa_layer.markers = markers(nasa_points, "#4da6ff")
            if comparison is None:
                comparison_status.value = (f"NASA FIRMS indisponível: {error}" if error else
                                           "NASA FIRMS · aguardando comparação")
            else:
                noun = "ponto próximo" if comparison.matches == 1 else "pontos próximos"
                comparison_status.value = (
                    f"NASA FIRMS VIIRS: {comparison.matches} {noun} de detecções INPE "
                    "(até 5 km e 2 h) · concordância entre catálogos"
                    + (" · última consulta salva" if cached else ""))
            map_comparison_status.value = comparison_status.value
            update_page()

        async def refresh_fire_data():
            nonlocal fire_syncing, place_data_cached
            if fire_syncing:
                return
            fire_syncing = True
            try:
                summary = await asyncio.to_thread(fetch_fire_summary)
            except (OSError, UnicodeError, ValueError) as exc:
                source_status.value = f"Dados do INPE indisponíveis: {exc}"
                history_source.value = (f"Consulta falhou; mantendo dados da última consulta: {exc}"
                                        if history_updated_at is not None else
                                        f"Histórico indisponível: {exc}")
                if public_web and history_updated_at is not None:
                    place_data_cached = True
                    render_place_result()
            else:
                show_summary(summary)
                show_comparison(None)
                snapshot_id = None
                try:
                    snapshot_id = await asyncio.to_thread(save_summary, monitoring_db, summary)
                    if not public_web:
                        render_monitoring_archive()
                except (OSError, sqlite3.Error, ValueError) as exc:
                    source_status.value += f" · não foi possível salvar localmente: {exc}"
                try:
                    comparison = await asyncio.to_thread(
                        fetch_nasa_comparison, summary.recent_points, summary.updated_at)
                except (OSError, UnicodeError, ValueError) as exc:
                    comparison = None
                    nasa_error = str(exc)
                else:
                    nasa_error = None
                show_comparison(comparison, nasa_error)
                if snapshot_id is not None:
                    try:
                        await asyncio.to_thread(save_comparison, monitoring_db, snapshot_id,
                                                comparison, nasa_error)
                        if not public_web:
                            render_monitoring_archive()
                    except (OSError, sqlite3.Error, ValueError) as exc:
                        comparison_status.value += f" · não foi possível salvar localmente: {exc}"
                        map_comparison_status.value = comparison_status.value
            finally:
                fire_syncing = False
                update_page()

        async def fire_loop():
            try:
                cached = await asyncio.to_thread(load_snapshot, monitoring_db)
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
                source_status.value = f"Cache local indisponível: {exc}"
                update_page()
            else:
                if cached is not None and history_updated_at is None:
                    show_summary(cached.summary, cached=True)
                    show_comparison(cached.comparison, cached.nasa_error, cached=True)
            while True:
                await refresh_fire_data()
                await asyncio.sleep(900)

        async def recent_sources_loop() -> None:
            while True:
                status_parts = []
                source_points = {}
                for source, fetch in (("inpe_10min", fetch_recent_inpe),
                                      ("nasa_viirs", fetch_recent_nasa)):
                    try:
                        points = await asyncio.to_thread(fetch)
                        await asyncio.to_thread(save_recent_observations, monitoring_db,
                                                source, points, datetime.now(timezone.utc))
                    except (OSError, UnicodeError, ValueError, sqlite3.Error) as exc:
                        status_parts.append(f"{source}: sem atualização ({exc})")
                    else:
                        source_points[source] = points
                        latest = max((point.recorded_at for point in points), default=None)
                        label = "INPE 10 min" if source == "inpe_10min" else "NASA VIIRS"
                        status_parts.append(f"{label}: {len(points)} leituras na América do Sul"
                                            + (f" · última {latest.astimezone().strftime('%d/%m %H:%M')}"
                                               if latest else ""))
                recent_source_status.value = " | ".join(status_parts)
                if len(source_points) != 2:
                    automatic_alert_status.value = "Alertas automáticos suspensos: fonte incompleta."
                else:
                    try:
                        now = datetime.now(timezone.utc)
                        foci = match_distinct_sensors(
                            source_points["inpe_10min"], source_points["nasa_viirs"], now)
                        if os.environ.get("SIA_AUTOMATIC_ALERTS") != "1":
                            automatic_alert_status.value = (
                                f"Alertas automáticos desativados · {len(foci)} cruzamento(s) "
                                "GOES-19/VIIRS recente(s).")
                        else:
                            allowed = {value.strip() for value in os.environ.get(
                                "SIA_AUTO_ALERT_DEVICE_IDS", "").split(",") if value.strip()}
                            if not allowed or "*" in allowed:
                                raise ValueError("informe IDs individuais em SIA_AUTO_ALERT_DEVICE_IDS")
                            remote = await asyncio.to_thread(fetch_cloud_devices)
                            registered = await asyncio.to_thread(load_devices, path)
                            merged, _ = merge_cloud_devices(registered, remote)
                            merged = [item for item in merged if item["id"] in allowed]
                            planned = plan_alerts(foci, merged, now)
                            attempted, accepted = await asyncio.to_thread(
                                dispatch_planned_alerts, monitoring_db, planned, now, history_db)
                            automatic_alert_status.value = (
                                f"Alertas automáticos: {len(foci)} cruzamento(s), "
                                f"{len(planned)} aparelho(s) elegível(is), "
                                f"{attempted} tentativa(s), {accepted} aceito(s) pelo FCM.")
                    except Exception as exc:
                        automatic_alert_status.value = f"Alertas automáticos suspensos: {exc}"
                update_page()
                await asyncio.sleep(600)

        async def sync_monitoring_cloud() -> None:
            if not cloud_history_enabled:
                return
            cloud_history_status.value = "Sincronizando resumos agregados..."
            update_page()
            try:
                count = await asyncio.to_thread(sync_monitoring_history, monitoring_db)
            except Exception as exc:  # Firestore pode devolver erros de rede/permissão de vários tipos.
                cloud_history_status.value = f"Sincronização pendente: {exc}"
            else:
                cloud_history_status.value = f"Cloud: {count} consulta(s) sincronizada(s) nesta tentativa."
                render_monitoring_archive()
            update_page()

        async def monitoring_cloud_loop() -> None:
            while True:
                await sync_monitoring_cloud()
                await asyncio.sleep(300)
        recent_alerts = section("Alertas recentes", [
            ft.Text("Os envios e destinatários ficam disponíveis apenas na área administrativa.",
                    color=MUTED),
        ] if public_web else [
            ft.Text("Últimos envios feitos por este painel; aceitação pelo FCM não confirma entrega.",
                    color=MUTED, size=12),
            recent_alerts_body,
        ])
        def fire_map(first_layer: ftm.MarkerLayer, second_layer: ftm.MarkerLayer,
                     zoom: float, *, preview: bool = False) -> ftm.Map:
            flags = (ftm.InteractionFlag.ALL & ~ftm.InteractionFlag.ROTATE
                     & ~ftm.InteractionFlag.PINCH_MOVE)
            if preview:
                flags &= ~ftm.InteractionFlag.SCROLL_WHEEL_ZOOM
            return ftm.Map(
                expand=True,
                bgcolor=DEVICE_BG,
                initial_center=ftm.MapLatitudeLongitude(-14.2, -52.5),
                initial_zoom=zoom,
                min_zoom=3, max_zoom=18, keep_alive=True,
                interaction_configuration=ftm.InteractionConfiguration(
                    flags=flags,
                    pinch_zoom_win_gestures=ftm.MultiFingerGesture.PINCH_ZOOM,
                    scroll_wheel_velocity=0.002,
                    cursor_keyboard_rotation_configuration=(
                        ftm.CursorKeyboardRotationConfiguration.disabled()),
                ),
                layers=[
                    ftm.TileLayer(
                        url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                        user_agent_package_name="sia-queimadas/1.0",
                    ),
                    event_home_layer if first_layer is inpe_layer else event_detail_layer,
                    area_layer if first_layer is inpe_layer else detail_area_layer,
                    second_layer, first_layer,
                    simulation_home_layer if first_layer is inpe_layer else simulation_detail_layer,
                    place_home_layer if first_layer is inpe_layer else place_detail_layer,
                    ftm.SimpleAttribution(text="© OpenStreetMap contributors"),
                ],
            )

        full_map = fire_map(detail_inpe_layer, detail_nasa_layer, 4.0)
        home_map = fire_map(inpe_layer, nasa_layer, 3.1, preview=True)

        def render_place_result() -> None:
            if selected_place is None:
                return
            if history_updated_at is None:
                place_status.value = f"{selected_place.name} · aguardando dados do INPE."
                place_results.controls = []
                update_page()
                return
            radius, hours = int(place_radius.value), int(place_period.value)
            nearby = nearby_detections(history_data, selected_place, radius, hours,
                                       history_updated_at)
            checked_at = history_updated_at.astimezone().strftime("%d/%m/%Y %H:%M")
            if hours == 24:
                period_label = (f"nas 24 h anteriores à última consulta salva de {checked_at}"
                                if place_data_cached else
                                f"nas últimas 24 h (consulta: {checked_at})")
            else:
                period_label = (f"nos 7 dias anteriores à última consulta salva de {checked_at}"
                                if place_data_cached else
                                f"nos últimos 7 dias (consulta: {checked_at})")
            if not nearby:
                place_status.value = (f"Nenhuma detecção encontrada em um raio de até {radius} km de "
                                      f"{selected_place.name} {period_label}.")
                place_results.controls = [ft.Text(
                    ("Os dados salvos não representam a situação atual. " if place_data_cached else "")
                    + "Isso não comprova ausência de fogo. Os dados dependem da passagem dos satélites.",
                    color=MUTED, size=12)]
            else:
                latest = max(item.detection.recorded_at for item in nearby)
                noun = "detecção" if len(nearby) == 1 else "detecções"
                place_status.value = (f"{format_pt_br_number(len(nearby))} {noun} em um raio de até {radius} km "
                                      f"de {selected_place.name} {period_label}. "
                                      f"Mais próxima: {nearby[0].distance_km:.1f} km · "
                                      f"última: {latest.astimezone().strftime('%d/%m %H:%M')}.")
                place_results.controls = [ft.Text(
                    f"{item.distance_km:.1f} km · {item.detection.state} · "
                    f"{item.detection.recorded_at.astimezone().strftime('%d/%m %H:%M')} · "
                    f"{item.detection.satellite or 'satélite não informado'}",
                    color=MUTED, size=12) for item in nearby[:3]]
                if place_data_cached:
                    place_results.controls.append(ft.Text(
                        "Os dados salvos não representam a situação atual.", color=MUTED, size=12))
            update_page()

        def clear_place_selection() -> None:
            nonlocal selected_place, place_matches
            selected_place = None
            place_matches = ()
            place_options.value = None
            place_options.options = []
            place_options.visible = False
            place_results.controls = []
            place_home_layer.markers = []
            place_detail_layer.markers = []

        def activate_place(place: SearchPlace) -> None:
            nonlocal selected_place
            selected_place = place
            marker = lambda: ftm.Marker(
                coordinates=ftm.MapLatitudeLongitude(place.latitude, place.longitude),
                content=ft.Icon(ft.Icons.PLACE, color=ft.Colors.WHITE, size=30),
                width=32, height=32,
            )
            place_home_layer.markers = [marker()]
            place_detail_layer.markers = [marker()]
            render_place_result()
            coordinates = ftm.MapLatitudeLongitude(place.latitude, place.longitude)
            page.run_task(home_map.center_on, coordinates, 8.0)

        def select_place(_) -> None:
            if place_options.value is not None:
                activate_place(place_matches[int(place_options.value)])

        async def find_place() -> None:
            nonlocal place_matches, place_request_id
            place_request_id += 1
            request_id = place_request_id
            query = place_input.value or ""
            clear_place_selection()
            place_status.value = "Buscando local..."
            update_page()
            try:
                matches = await asyncio.to_thread(search_brazilian_places, query)
            except (OSError, ValueError, TypeError) as exc:
                if request_id != place_request_id:
                    return
                place_status.value = f"Não foi possível buscar o local: {exc}"
                update_page()
                return
            if request_id != place_request_id:
                return
            place_matches = matches
            place_options.options = [ft.DropdownOption(key=str(index), text=place.name)
                                     for index, place in enumerate(matches)]
            place_options.visible = len(matches) > 1
            if not matches:
                place_options.value = None
                place_status.value = "Local não encontrado. Tente outra cidade ou CEP."
                update_page()
            else:
                place_options.value = "0"
                activate_place(matches[0])

        async def use_current_place() -> None:
            nonlocal place_request_id
            if geolocator is None:
                return
            place_request_id += 1
            request_id = place_request_id
            clear_place_selection()
            place_status.value = "Solicitando sua localização ao navegador..."
            update_page()
            try:
                position = await geolocator.get_current_position()
                if position.latitude is None or position.longitude is None:
                    raise ValueError("O navegador não informou coordenadas.")
            except Exception as exc:
                if request_id != place_request_id:
                    return
                place_status.value = (f"Localização indisponível: {exc}. "
                                      "Você pode buscar uma cidade ou CEP.")
                update_page()
                return
            if request_id != place_request_id:
                return
            activate_place(SearchPlace("Minha localização", position.latitude,
                                       position.longitude))

        place_options.on_select = select_place
        place_radius.on_select = lambda _: render_place_result()
        place_period.on_select = lambda _: render_place_result()
        place_input.on_submit = lambda _: page.run_task(find_place)
        public_place_section = section("Consultar um local", [
            ft.Row([place_input,
                    ft.TextButton("Buscar local", on_click=lambda _: page.run_task(find_place)),
                    ft.TextButton("Usar minha localização",
                                  on_click=lambda _: page.run_task(use_current_place))], wrap=True),
            place_options,
            ft.Row([place_radius, place_period], wrap=True),
            place_status,
            place_results,
            ft.Text("Detecções de satélite, não incêndios confirmados. Distâncias em linha reta. "
                    "Busca de cidades/CEPs: Open-Meteo/GeoNames (CC BY 4.0).",
                    color=MUTED, size=12),
        ])

        def map_control(icon: ft.Icons, tooltip: str, top: int, action) -> ft.IconButton:
            return ft.IconButton(
                icon=icon, tooltip=tooltip, icon_color=ft.Colors.WHITE,
                bgcolor=CARD_BG, width=40, height=40, top=top, right=8,
                on_click=lambda _: action(),
            )

        def map_stack(map_control_target: ftm.Map, *, preview: bool = False) -> ft.Stack:
            reset_zoom = 3.1 if preview else 4.0
            controls = [
                map_control(ft.Icons.ADD, "Aproximar", 8,
                            lambda: page.run_task(map_control_target.zoom_in)),
                map_control(ft.Icons.REMOVE, "Afastar", 52,
                            lambda: page.run_task(map_control_target.zoom_out)),
                map_control(ft.Icons.PUBLIC, "Ver Brasil", 96,
                            lambda: page.run_task(map_control_target.center_on,
                                                  ftm.MapLatitudeLongitude(-14.2, -52.5), reset_zoom)),
            ]
            if preview:
                controls.append(ft.IconButton(
                    icon=ft.Icons.OPEN_IN_FULL, tooltip="Abrir mapa ampliado",
                    bgcolor=CARD_BG, icon_color=ft.Colors.WHITE, width=40, height=40,
                    top=8, left=8, on_click=lambda _: show_view("Mapa"),
                ))
            return ft.Stack(controls=[map_control_target, *controls], expand=True)

        occurrence_map = section("Mapa de detecções", [
            ft.Container(
                content=map_stack(home_map, preview=True),
                height=250, bgcolor=DEVICE_BG, border_radius=12,
            ),
        ])
        map_panel = ft.Column([
            ft.Row([
                ft.Text("Clique em um foco laranja para delimitar os focos próximos · azul: NASA próxima · amostra de até 120 por fonte",
                        color=MUTED),
                ft.TextButton("Limpar focos", on_click=lambda _: clear_focus_selection()),
            ], wrap=True),
            ft.Container(content=map_stack(full_map), height=520,
                         bgcolor=DEVICE_BG, border_radius=12),
            area_map_status,
            focus_weather_map,
            event_map_status,
            map_comparison_status,
            *([simulation_map_status] if not public_web else []),
            *([recent_source_status] if not public_web else []),
            *([automatic_alert_status] if not public_web else []),
        ], spacing=12, visible=False,
           horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

        event_syncing = False
        current_events: tuple[FireEvent, ...] = ()
        event_source_time = None

        incident_event_id = ft.TextField(label="ID do evento INPE", width=180)
        incident_reviewer = ft.TextField(label="Responsável pela análise", width=240)
        incident_note = ft.TextField(label="Justificativa ou evidência", width=470)
        incident_radius = ft.TextField(label="Raio de aviso (km)", width=180)
        incident_status = ft.Text("Selecione um evento do INPE para análise.", color=MUTED)
        incident_list = ft.Column(spacing=8)

        def render_incidents() -> None:
            try:
                incidents = list_incidents(monitoring_db)
            except (OSError, sqlite3.Error, ValueError) as exc:
                incident_status.value = f"Registro de ocorrências indisponível: {exc}"
                incident_list.controls = []
                update_page()
                return
            incident_list.controls = [ft.Container(
                content=ft.Column([
                    ft.Text(f"#{item.source_event_id} · {item.fire_type} · {item.states} · "
                            f"{'Em análise' if item.status == 'pending' else 'Validado pelo operador' if item.status == 'validated' else 'Descartado'}",
                            weight=ft.FontWeight.BOLD),
                    ft.Text(f"Centro: {item.latitude:.4f}, {item.longitude:.4f}" +
                            (f" · raio de aviso: {item.radius_km:g} km" if item.radius_km else ""),
                            color=MUTED, size=12),
                    *([ft.Row([
                        ft.TextButton("Validar", on_click=lambda _, record=item:
                                      confirm_incident_review(record, "validated")),
                        ft.TextButton("Descartar", on_click=lambda _, record=item:
                                      confirm_incident_review(record, "rejected")),
                    ])] if item.status == "pending" else [
                        ft.Text(f"{item.reviewer} · {item.review_note}", color=MUTED, size=12),
                        *([ft.TextButton("Selecionar aparelhos na área",
                                         on_click=lambda _, record=item: preview_area_selection(record))]
                          if item.status == "validated" else []),
                    ]),
                ], spacing=5), padding=12, bgcolor=DEVICE_BG, border_radius=12,
            ) for item in incidents] or [ft.Text("Nenhuma ocorrência cadastrada para análise.", color=MUTED)]
            update_page()

        def add_incident(event_id: int) -> None:
            if event_source_time is None:
                incident_status.value = "Aguarde a consulta de eventos do INPE."
                update_page()
                return
            event = next((item for item in current_events if item.event_id == event_id), None)
            if event is None:
                incident_status.value = "ID não encontrado na última consulta de eventos."
                update_page()
                return
            try:
                register_event(monitoring_db, event, event_source_time)
            except (OSError, sqlite3.Error, ValueError) as exc:
                incident_status.value = str(exc)
            else:
                incident_status.value = (f"Evento #{event_id} cadastrado para análise. "
                                         "Nenhum alerta foi enviado.")
                incident_event_id.value = ""
                render_incidents()
            update_page()

        def add_incident_from_field(_) -> None:
            try:
                event_id = int((incident_event_id.value or "").strip())
            except ValueError:
                incident_status.value = "Informe um ID numérico de evento do INPE."
                update_page()
                return
            add_incident(event_id)

        def confirm_incident_review(record: Incident, decision: str) -> None:
            try:
                radius = (float((incident_radius.value or "").replace(",", "."))
                          if decision == "validated" else None)
            except ValueError:
                incident_status.value = "Informe um raio de aviso numérico."
                update_page()
                return
            reviewer = incident_reviewer.value or ""
            note = incident_note.value or ""
            if not reviewer.strip() or not note.strip():
                incident_status.value = "Informe responsável e justificativa antes de analisar."
                update_page()
                return

            def apply_review(_) -> None:
                page.pop_dialog()
                try:
                    review_incident(monitoring_db, record.incident_id, decision,
                                    reviewer, note, radius)
                except (OSError, sqlite3.Error, ValueError) as exc:
                    incident_status.value = str(exc)
                else:
                    incident_status.value = (f"Evento #{record.source_event_id} "
                                             + ("validado pelo operador" if decision == "validated"
                                                else "descartado") + ". Nenhum alerta foi enviado.")
                    incident_note.value = ""
                    render_incidents()
                update_page()

            page.show_dialog(ft.AlertDialog(
                modal=True, title=ft.Text("Confirmar análise da ocorrência"),
                content=ft.Text(f"Evento INPE #{record.source_event_id} · {record.states}\n"
                                f"Decisão: {'Validar' if decision == 'validated' else 'Descartar'}\n"
                                f"Responsável: {reviewer.strip()}\nJustificativa: {note.strip()}\n"
                                + (f"Raio de aviso: {radius:g} km\n" if radius is not None else "")
                                + "Esta ação não envia alertas."),
                actions=[ft.TextButton("Cancelar", on_click=lambda _: page.pop_dialog()),
                         ft.Button("Confirmar análise", on_click=apply_review)],
            ))

        def preview_area_selection(record: Incident) -> None:
            from datetime import datetime, timezone

            try:
                suggestion = select_devices_in_area(devices, record, alert_type.value,
                                                     datetime.now(timezone.utc))
            except ValueError as exc:
                incident_status.value = str(exc)
                update_page()
                return
            eligible = set(suggestion.device_ids)
            names = [f"{item['id']} · {item['name']}" for item in devices if item["id"] in eligible]
            details = (f"Evento #{record.source_event_id} · raio de {record.radius_km:g} km\n"
                       f"Perfil: {PROFILE_LABELS[alert_type.value]}\n"
                       f"Aparelhos sugeridos: {len(eligible)}\n"
                       f"Sem posição: {suggestion.missing_location} · posição antiga: "
                       f"{suggestion.stale_location} · imprecisa: {suggestion.imprecise_location} · "
                       f"fora da área: {suggestion.outside_area}\n\n"
                       + "\n".join(names)
                       + "\n\nA posição deve ter até 24 h, precisão de até 1 km e estar "
                         "inteiramente dentro do raio considerando a precisão. "
                         "Aplicar substitui a seleção atual; o envio continua manual.")

            def apply_selection(_) -> None:
                selected.clear()
                selected.update(eligible)
                page.pop_dialog()
                refresh()
                incident_status.value = (f"{len(eligible)} aparelho(s) selecionado(s) para revisão "
                                         "do alerta. Nenhuma mensagem foi enviada.")
                update_page()

            page.show_dialog(ft.AlertDialog(
                modal=True, title=ft.Text("Revisar aparelhos na área"),
                content=ft.Text(details, selectable=True), scrollable=True,
                actions=[ft.TextButton("Cancelar", on_click=lambda _: page.pop_dialog()),
                         ft.Button("Aplicar seleção", disabled=not eligible,
                                   on_click=apply_selection)],
            ))

        def select_fire_event(event: FireEvent) -> None:
            center = event_bounds(event.geometry)
            outlines = event_outlines(event.geometry)
            if center is None or not outlines:
                event_map_status.value = f"Evento #{event.event_id}: contorno indisponível na fonte."
                update_page()
                return
            for layer in (event_home_layer, event_detail_layer):
                layer.polygons = [ftm.PolygonMarker(
                    coordinates=[ftm.MapLatitudeLongitude(lat, lon) for lat, lon in outline],
                    color="#00ffd166", border_color="#ffd166", border_stroke_width=2,
                ) for outline in outlines]
            area = (f"{format_pt_br_number(event.area_km2, 1)} km²" if event.area_km2 is not None
                    else "área não informada")
            event_map_status.value = (f"Evento INPE #{event.event_id} · {event.fire_type} · "
                                      f"{event.states} · {area} estimados · "
                                      "contorno exterior em prévia (até 20 partes)")
            show_view("Mapa")
            page.run_task(full_map.center_on, ftm.MapLatitudeLongitude(*center), 8.0)

        def show_fire_events(snapshot: FireEventsSnapshot, *, cached: bool = False) -> None:
            nonlocal current_events, event_source_time
            current_events = snapshot.events
            event_source_time = snapshot.updated_at
            event_count.value = format_pt_br_number(len(snapshot.events))
            event_area.value = format_pt_br_number(snapshot.estimated_area_km2, 1)
            source_time = snapshot.updated_at.astimezone().strftime("%d/%m/%Y %H:%M")
            event_status.value = ("INPE Eventos de Fogo · produto provisório · "
                                  + ("última consulta salva: " if cached else "fonte atualizada: ")
                                  + source_time)
            largest = sorted(snapshot.events, key=lambda event: event.area_km2 or 0, reverse=True)[:8]
            event_list.controls = [ft.Column([
                ft.Text(f"#{event.event_id} · {event.fire_type} · {event.states}"),
                ft.Row([
                    ft.Text(f"{format_pt_br_number(event.area_km2, 1)} km²"
                            if event.area_km2 is not None else "área indisponível", color=MUTED),
                    ft.TextButton("Ver contorno", on_click=lambda _, item=event: select_fire_event(item)),
                    *([] if public_web else [ft.TextButton(
                        "Cadastrar para análise", on_click=lambda _, item=event: add_incident(item.event_id))]),
                ], wrap=True),
            ], spacing=2) for event in largest] or [ft.Text("Nenhum evento no arquivo atual.", color=MUTED)]
            update_page()

        async def refresh_fire_events() -> None:
            nonlocal event_syncing
            if event_syncing:
                return
            event_syncing = True
            try:
                try:
                    snapshot = await asyncio.to_thread(fetch_active_events)
                except (OSError, sqlite3.Error, ValueError) as exc:
                    event_status.value = f"Eventos do INPE indisponíveis: {exc} · mantendo última consulta"
                    return
                show_fire_events(snapshot)
                try:
                    await asyncio.to_thread(save_fire_events, monitoring_db, snapshot)
                except (OSError, sqlite3.Error) as exc:
                    event_status.value += f" · falha ao salvar localmente: {exc}"
            finally:
                event_syncing = False
                update_page()

        async def event_loop() -> None:
            try:
                cached = await asyncio.to_thread(load_fire_events, monitoring_db)
            except (OSError, sqlite3.Error, ValueError) as exc:
                event_status.value = f"Cache de eventos indisponível: {exc}"
                update_page()
            else:
                if cached is not None:
                    show_fire_events(cached, cached=True)
            while True:
                await refresh_fire_events()
                await asyncio.sleep(3600)

        event_section = section("Eventos de fogo do INPE", [
            ft.Row([event_status, ft.TextButton("Atualizar eventos",
                    on_click=lambda _: page.run_task(refresh_fire_events))], wrap=True),
            ft.Text("Produto provisório, em validação. A área é estimada pelo INPE e "
                    "acumulada nos eventos do arquivo atual; não equivale à área queimada hoje.",
                    color=MUTED, size=12),
            ft.Text("Maiores áreas estimadas · selecione para visualizar o contorno no mapa", color=MUTED),
            event_list,
        ])
        incident_section = section("Ocorrências em análise", [
            ft.Text("Eventos do INPE são provisórios. A validação abaixo registra a triagem do "
                    "operador; não comprova vistoria em campo nem dispara alertas.", color=MUTED, size=12),
            ft.Row([incident_event_id, ft.TextButton("Cadastrar evento",
                    on_click=add_incident_from_field)], wrap=True),
            ft.Row([incident_reviewer, incident_note, incident_radius], wrap=True),
            incident_status,
            incident_list,
        ])
        simulation_latitude = ft.TextField(label="Latitude do foco simulado", width=220)
        simulation_longitude = ft.TextField(label="Longitude do foco simulado", width=220)
        simulation_device_id = ft.TextField(label="ID do aparelho de teste", width=300)
        simulation_status = ft.Text("Simulação isolada dos dados oficiais; nenhum foco criado.",
                                    color=MUTED, selectable=True)
        simulation_focus: ConfirmedFocus | None = None
        simulation_device_ids: set[str] = set()

        async def create_simulated_focus() -> None:
            nonlocal simulation_focus, simulation_device_ids
            try:
                latitude = float((simulation_latitude.value or "").replace(",", "."))
                longitude = float((simulation_longitude.value or "").replace(",", "."))
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    raise ValueError
            except (TypeError, ValueError):
                simulation_status.value = "Informe latitude e longitude válidas para a simulação."
                update_page()
                return
            target_id = (simulation_device_id.value or "").strip()
            if not target_id:
                simulation_status.value = "Informe o ID de um único aparelho de teste."
                update_page()
                return
            now = datetime.now(timezone.utc)
            simulation_focus = ConfirmedFocus(
                f"SIM:{uuid4().hex}", latitude, longitude, now, "SIMULAÇÃO", "SIMULAÇÃO")
            simulation_device_ids = set()
            def marker() -> ftm.Marker:
                return ftm.Marker(
                    coordinates=ftm.MapLatitudeLongitude(latitude, longitude),
                    content=ft.Container(
                        width=30, height=30, bgcolor="#8753d1", border_radius=15,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Text("S", color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD),
                        tooltip="SIMULAÇÃO · não é um foco real"),
                    width=30, height=30)
            simulation_home_layer.markers = [marker()]
            simulation_detail_layer.markers = [marker()]
            simulation_map_status.value = (
                f"SIMULAÇÃO: foco fictício em {latitude:.4f}, {longitude:.4f} · "
                "não entra nos dados INPE/NASA nem dispara aviso sozinho.")
            try:
                remote = await asyncio.to_thread(fetch_cloud_devices)
                registered = await asyncio.to_thread(load_devices, path)
                merged, _ = merge_cloud_devices(registered, remote)
                selected = [dict(item, auto_alert_opt_in="true") for item in merged
                            if item["id"] == target_id]
                planned = plan_alerts((simulation_focus,), selected, now)
                simulation_device_ids = {item.device["id"] for item in planned}
                names = ", ".join(item.device["name"] for item in planned)
                simulation_status.value = (
                    f"Foco fictício criado · raio 10 km · {len(planned)} aparelho de teste "
                    f"com posição recente: {names or 'nenhum'}. "
                    "Use o botão de envio apenas para um teste identificado.")
            except Exception as exc:
                simulation_status.value = f"Foco fictício criado; prévia dos aparelhos indisponível: {exc}"
            show_view("Mapa")
            page.run_task(full_map.center_on,
                          ftm.MapLatitudeLongitude(latitude, longitude), 10.0)
            update_page()

        def clear_simulation(_) -> None:
            nonlocal simulation_focus, simulation_device_ids
            simulation_focus = None
            simulation_device_ids = set()
            simulation_home_layer.markers = []
            simulation_detail_layer.markers = []
            simulation_status.value = "Simulação removida."
            simulation_map_status.value = "Nenhum foco simulado no mapa."
            update_page()

        def confirm_simulation_send(_) -> None:
            if simulation_focus is None or not simulation_device_ids:
                simulation_status.value = "Crie o foco e confira ao menos um aparelho elegível."
                update_page()
                return
            focus = simulation_focus
            preview_ids = simulation_device_ids.copy()

            async def send_simulation(_):
                page.pop_dialog()
                try:
                    remote = await asyncio.to_thread(fetch_cloud_devices)
                    registered = await asyncio.to_thread(load_devices, path)
                    merged, _ = merge_cloud_devices(registered, remote)
                    eligible = [dict(item, auto_alert_opt_in="true") for item in merged
                                if item["id"] in preview_ids]
                    planned = plan_alerts((focus,), eligible, datetime.now(timezone.utc))
                    if not planned or datetime.now(timezone.utc) - focus.observed_at > timedelta(minutes=10):
                        simulation_status.value = "Prévia expirou ou aparelho deixou de ser elegível; crie novo foco fictício."
                        update_page()
                        return
                    recipients_snapshot = [item.device.copy() for item in planned]
                    payload = build_alert_data(
                        "populacao", "simulação",
                        "SIMULAÇÃO DE TESTE. Nenhum incêndio confirmado. Aviso para validar o aplicativo.")
                    payload.update({"alerta_automatico": "1", "simulacao": "1"})
                    receipt_ids = {item["id"]: uuid4().hex for item in recipients_snapshot}
                    responses = await asyncio.to_thread(dispatch_alert, recipients_snapshot,
                                                        payload, receipt_ids)
                    await asyncio.to_thread(save_dispatch_results, history_db, payload,
                                            recipients_snapshot, responses, None, receipt_ids)
                    accepted = sum(result.startswith("Aceito pelo FCM:") for _, result in responses)
                    simulation_status.value = (
                        f"SIMULAÇÃO: {accepted}/{len(responses)} envio(s) aceito(s) pelo FCM; "
                        "confira o aviso no aparelho.")
                    render_sent_history(reset_page=True)
                except Exception as exc:
                    simulation_status.value = f"SIMULAÇÃO não concluída: {exc}"
                update_page()

            page.show_dialog(ft.AlertDialog(
                modal=True, title=ft.Text("Confirmar envio de SIMULAÇÃO"),
                content=ft.Text(f"Aviso fictício para o aparelho {next(iter(preview_ids))}. "
                                "Aparecerá como SIMULAÇÃO, sem sirene. O FCM será usado de verdade. "
                                "O aceite de avisos reais não é exigido neste teste."),
                actions=[ft.TextButton("Cancelar", on_click=lambda _: page.pop_dialog()),
                         ft.Button("Enviar simulação", on_click=send_simulation)],
            ))

        simulation_section = section("Simular foco para teste", [
            ft.Text("Informe coordenadas e o ID de um aparelho de teste em até 10 km. "
                    "O marcador roxo S é fictício e fica separado dos dados oficiais.",
                    color=MUTED, size=12),
            ft.Row([simulation_latitude, simulation_longitude, simulation_device_id], wrap=True),
            ft.Row([ft.Button("Criar foco simulado",
                              on_click=lambda _: page.run_task(create_simulated_focus)),
                    ft.TextButton("Remover simulação", on_click=clear_simulation),
                    ft.TextButton("Enviar aviso de SIMULAÇÃO", on_click=confirm_simulation_send)],
                   wrap=True),
            simulation_status,
        ])
        cloud_history_section = section("Histórico na nuvem", [
            ft.Text("Envio opcional ao Firestore apenas de horários e contagens agregadas. "
                    "Aparelhos, coordenadas e tokens não entram neste histórico.", color=MUTED, size=12),
            cloud_history_status,
            ft.TextButton("Sincronizar histórico", disabled=not cloud_history_enabled,
                          on_click=lambda _: page.run_task(sync_monitoring_cloud)),
        ])
        history_panel = ft.Column([
            *([] if public_web else [section("Envios de alertas", [
                ft.Row([sent_history_status, ft.TextButton(
                    "Atualizar envios", on_click=lambda _: render_sent_history()),
                    ft.TextButton("Consultar confirmações",
                                  on_click=lambda _: page.run_task(refresh_receipts))], wrap=True),
                ft.Row([sent_history_table], scroll=ft.ScrollMode.AUTO),
                ft.Row([sent_history_previous, sent_history_page_label,
                        sent_history_next], wrap=True),
                ft.Text("O FCM confirma aceitação. 'Processado pelo app' indica que a apresentação "
                        "foi iniciada; 'OK no app' indica toque do usuário. Sem confirmação não "
                        "significa que o alerta não chegou.", color=MUTED, size=12),
            ])]),
            *([] if public_web else [section("Histórico de consultas", [
                archive_status, archive_list,
            ])]),
            section("Registros do INPE", [
                history_source,
                ft.Row([history_region, history_period, history_export], wrap=True),
                history_count,
                ft.Row([history_table], scroll=ft.ScrollMode.AUTO),
                ft.Row([history_previous, history_page_label, history_next], wrap=True),
                history_export_status,
            ]),
        ], spacing=16, visible=False,
           horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        weather_region = ft.Dropdown(
            label="Selecionar região", width=230,
            options=[ft.DropdownOption(key=name, text=name) for name in REGIONS],
        )
        weather_status = ft.Text("Selecione uma região para consultar o clima.", color=MUTED)
        weather_details = ft.Column(spacing=4)
        weather_request_id = 0
        weather_refresh = ft.TextButton("Atualizar clima", disabled=True,
                                        on_click=lambda _: start_weather_refresh())

        def show_weather(weather: RegionWeather, *, cached: bool = False) -> None:
            weather_details.controls = [
                ft.Text(f"Referência: {weather.location}", weight=ft.FontWeight.BOLD),
                ft.Text(f"Temperatura: {weather.temperature_c:.1f} °C"),
                ft.Text(f"Umidade do ar: {weather.humidity_pct:.0f}%"),
                ft.Text(f"Velocidade do vento: {weather.wind_kmh:.1f} km/h"),
                ft.Text(f"Índice UV: {weather.uv_index:.1f}"),
                ft.Text(f"Visibilidade: {weather.visibility_km:.1f} km"),
                ft.Text("Leitura: " + weather.observed_at.astimezone().strftime("%d/%m/%Y %H:%M")
                        + (" · última leitura salva" if cached else ""), color=MUTED, size=12),
            ]

        def start_weather_refresh() -> None:
            nonlocal weather_request_id
            weather_request_id += 1
            page.run_task(refresh_region_weather, weather_region.value, weather_request_id)

        async def refresh_region_weather(region: str | None, request_id: int) -> None:
            if region not in REGION_LOCATIONS:
                return

            def current_request() -> bool:
                return weather_region.value == region and request_id == weather_request_id

            if not current_request():
                return
            weather_refresh.disabled = True
            weather_status.value = f"Consultando clima em {REGION_LOCATIONS[region][0]}..."
            try:
                try:
                    cached = await asyncio.to_thread(load_region_weather, monitoring_db, region)
                except sqlite3.Error:
                    cached = None
                    if current_request():
                        weather_status.value = "Cache local indisponível; consultando clima..."
                if not current_request():
                    return
                if cached is not None:
                    show_weather(cached, cached=True)
                else:
                    weather_details.controls = []
                update_page()
                try:
                    weather = await asyncio.to_thread(fetch_region_weather, region)
                except (OSError, ValueError) as exc:
                    if current_request():
                        weather_status.value = f"Clima indisponível: {exc}"
                else:
                    if current_request():
                        show_weather(weather)
                        weather_status.value = "Condições pontuais · fonte: Open-Meteo"
                        try:
                            await asyncio.to_thread(save_region_weather, monitoring_db, weather)
                        except sqlite3.Error:
                            if current_request():
                                weather_status.value += " · não foi possível salvar a leitura local"
            finally:
                if current_request():
                    weather_refresh.disabled = False
                    update_page()

        def on_weather_region_change(_) -> None:
            weather_details.controls = []
            weather_refresh.disabled = not weather_region.value
            start_weather_refresh()

        weather_region.on_change = on_weather_region_change
        regional_weather = section("Condições por região", [
            ft.Row([weather_region, weather_refresh], wrap=True),
            weather_status,
            weather_details,
            ft.Text("Leitura de uma cidade de referência; não representa toda a região. "
                    "Dados: Open-Meteo (CC BY 4.0).", color=MUTED, size=12),
        ])
        for card, columns in ((chart, 7), (recent_alerts, 7),
                              (occurrence_map, 5), (regional_weather, 5)):
            card.col = {"xs": 12, "sm": columns}
        home_panel = ft.Column([
            *([public_place_section] if public_web else []),
            ft.Row([source_status, ft.TextButton("Atualizar dados",
                    on_click=lambda _: page.run_task(refresh_fire_data))], wrap=True),
            updated_at,
            ft.Text("Mapa: clique em um foco laranja para calcular a área próxima · azul NASA próxima",
                    color=MUTED, size=12),
            comparison_status,
            ft.ResponsiveRow([
                metric_card("Detecções (24 h)", ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED,
                            fire_count, "Observações de satélite no Brasil"),
                metric_card("Área delimitada pelos focos (km²)", ft.Icons.TERRAIN_OUTLINED,
                            area_value, area_caption),
                metric_card("Detecções (7 dias)", ft.Icons.ASSESSMENT_OUTLINED,
                            weekly_count, "Observações de satélite no Brasil"),
            ], spacing=12, run_spacing=12),
            ft.ResponsiveRow([
                metric_card("Eventos de fogo monitorados", ft.Icons.WARNING_AMBER_OUTLINED,
                            event_count, "INPE · arquivo de eventos ativos · produto provisório", 6),
                metric_card("Área queimada estimada (km²)", ft.Icons.TERRAIN_OUTLINED,
                            event_area, "INPE · acumulada nos eventos ativos · estimativa provisória", 6),
            ], spacing=12, run_spacing=12),
            ft.ResponsiveRow([
                chart, occurrence_map,
            ], spacing=16, run_spacing=16),
            ft.ResponsiveRow([
                recent_alerts, regional_weather,
            ], spacing=16, run_spacing=16),
            event_section,
        ], spacing=16, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        settings_panel = ft.Column([preparation, recipients, review, registration,
                                    incident_section, simulation_section,
                                    cloud_history_section] if not public_web else [],
                                   spacing=16, visible=False,
                                   horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        heading = ft.Text("Painel de controle", size=28, weight=ft.FontWeight.BOLD)
        subtitle = ft.Text("Monitoramento de incêndios", color=MUTED)
        nav_buttons: dict[str, ft.Button] = {}

        def show_view(view: str) -> None:
            if public_web and view == "Configurações":
                return
            home_panel.visible = view == "Home"
            map_panel.visible = view == "Mapa"
            history_panel.visible = view == "Histórico"
            settings_panel.visible = not public_web and view == "Configurações"
            heading.value = ("Painel de controle" if view == "Home" else
                             "Mapa de detecções" if view == "Mapa" else
                             "Histórico de detecções" if view == "Histórico" else "Configurações")
            subtitle.value = ("Monitoramento de incêndios" if view == "Home" else
                              "Explore as detecções recentes do INPE e os pontos NASA próximos"
                              if view == "Mapa" else
                              ("Consulte as detecções do INPE dos últimos 7 dias" if public_web else
                               "Consulte envios do painel e detecções do INPE dos últimos 7 dias")
                              if view == "Histórico" else
                              "Alertas, destinatários e cadastro de celulares")
            for label, button in nav_buttons.items():
                button.bgcolor = ACCENT if label == view else SIDEBAR_BG
                button.color = PANEL_BG if label == view else ft.Colors.WHITE
            update_page()
            if public_web and selected_place is not None and view in ("Home", "Mapa"):
                target_map = home_map if view == "Home" else full_map
                page.run_task(target_map.center_on,
                              ftm.MapLatitudeLongitude(selected_place.latitude,
                                                       selected_place.longitude), 8.0)

        navigation = [("Home", ft.Icons.HOME_OUTLINED),
                      ("Mapa", ft.Icons.MAP_OUTLINED),
                      ("Histórico", ft.Icons.HISTORY_OUTLINED)]
        if not public_web:
            navigation.append(("Configurações", ft.Icons.SETTINGS_OUTLINED))
        for label, icon in navigation:
            nav_buttons[label] = ft.Button(
                label, icon=icon, width=190, bgcolor=ACCENT if label == "Home" else SIDEBAR_BG,
                color=PANEL_BG if label == "Home" else ft.Colors.WHITE,
                on_click=lambda _, target=label: show_view(target),
            )

        sidebar = ft.Container(
            content=ft.Column([
                ft.Row([ft.Icon(ft.Icons.LOCAL_FIRE_DEPARTMENT, color=ACCENT, size=34),
                        ft.Text("FOGO\nMONITOR", weight=ft.FontWeight.BOLD, size=17)]),
                ft.Divider(color=DEVICE_BG),
                *nav_buttons.values(),
            ], spacing=12),
            width=230, padding=20, bgcolor=SIDEBAR_BG, border_radius=16,
        )
        content = ft.Column([
            ft.Container(content=ft.Column([heading, subtitle], spacing=4),
                         padding=24, bgcolor=CARD_BG, border_radius=16),
            home_panel,
            map_panel,
            history_panel,
            *([] if public_web else [settings_panel]),
        ], spacing=16, expand=True, scroll=ft.ScrollMode.AUTO,
           horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        page.add(ft.SafeArea(content=ft.Container(
            content=ft.Row([sidebar, content], spacing=16,
                           vertical_alignment=ft.CrossAxisAlignment.START, expand=True),
            image=ft.DecorationImage(
                src="wildfire-reference.jpeg", fit=ft.BoxFit.COVER,
                alignment=ft.Alignment.BOTTOM_CENTER, opacity=1.0,
            ),
            bgcolor=PANEL_BG, padding=20, expand=True,
        ), expand=True))
        if not public_web:
            alert_type.on_select = on_type_change
            group_filter.on_select = lambda _: refresh()
            refresh()
            render_sent_history()
            render_incidents()
            render_monitoring_archive()
        recent_task = page.run_task(recent_sources_loop) if not public_web else None
        fire_task = page.run_task(fire_loop)
        event_task = page.run_task(event_loop)
        sync_task = page.run_task(sync_loop) if not public_web else None
        cloud_task = (page.run_task(monitoring_cloud_loop)
                      if cloud_history_enabled and not public_web else None)

        def stop_background_tasks(_) -> None:
            nonlocal closing
            closing = True
            fire_task.cancel()
            if recent_task is not None:
                recent_task.cancel()
            event_task.cancel()
            if sync_task is not None:
                sync_task.cancel()
            if cloud_task is not None:
                cloud_task.cancel()

        page.on_disconnect = stop_background_tasks
        page.on_close = stop_background_tasks

    return main


if __name__ == "__main__":
    ft.run(make_main(), assets_dir=str(ASSETS_DIR))
