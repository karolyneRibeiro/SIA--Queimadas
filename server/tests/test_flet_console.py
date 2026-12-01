import asyncio
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import flet as ft
import flet_geolocator as ftg
import flet_map as ftm

import flet_console as panel
from app.alert_history import list_dispatch_results
from app.incident_registry import list_incidents
from app.fire_data import FireDetection, FirePoint, FireSummary, NasaComparison
from app.monitoring_store import (load_region_weather, load_snapshot, save_comparison,
                                  save_summary)
from app.public_lookup import SearchPlace
from tests.test_fire_events import example_geometry
from prototype_console import save_devices
from prototype_console import load_devices


def walk(control):
    yield control
    for child in getattr(control, "controls", []) or []:
        yield from walk(child)
    content = getattr(control, "content", None)
    if isinstance(content, ft.Control):
        yield from walk(content)


def open_settings(page):
    root = page.add.call_args.args[0]
    button = next(item for item in walk(root) if isinstance(item, ft.Button)
                  and item.content == "Configurações")
    button.on_click(None)


class FletConsoleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "devices.json"
        self.devices = [
            {"id": "CEL-01", "name": "Um", "profile": "populacao", "group": "Centro", "token": "token-1"},
            {"id": "CEL-02", "name": "Dois", "profile": "servicos", "group": "Norte", "token": "token-2"},
        ]

    def test_registration_rejects_duplicate_token_and_keeps_other_device(self):
        with self.assertRaisesRegex(ValueError, "pertence a outro"):
            panel.upsert_device(self.devices, "CEL-02", "Dois", "servicos", "Norte", "token-1")
        updated = panel.upsert_device(self.devices, "cel-02", "Dois novo", "servicos", "Sul", "novo")
        self.assertEqual(len(updated), 2)
        self.assertEqual(updated[1]["id"], "CEL-02")
        self.assertEqual(updated[1]["token"], "novo")
        self.assertEqual(self.devices[1]["token"], "token-2")

    def test_edit_keeps_cloud_identity_for_future_token_refresh(self):
        existing = [{**self.devices[0], "cloud_uid": "uid-estavel", "model": "CPH2695",
                     "version_name": "1.1.7", "version_code": "7"}]
        updated = panel.upsert_device(existing, "CEL-01", "Novo nome", "populacao", "Centro", "token-novo")
        self.assertEqual(updated[0]["cloud_uid"], "uid-estavel")
        self.assertIn("CPH2695 · 1.1.7 (build 7)", panel.device_label(updated[0]))

    def test_selection_rejects_missing_device(self):
        with self.assertRaisesRegex(ValueError, "mudou"):
            panel.selected_devices(self.devices, {"CEL-01", "CEL-03"})

    def test_sidebar_navigation_keeps_existing_form_values(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        controls = list(walk(page.add.call_args.args[0]))
        buttons = {item.content: item for item in controls
                   if isinstance(item, ft.Button) and isinstance(item.content, str)}
        fields = {item.label: item for item in controls if isinstance(item, ft.TextField)}
        preparation = next(item for item in controls if isinstance(item, ft.Container)
                           and isinstance(item.content, ft.Column)
                           and isinstance(item.content.controls[0], ft.Text)
                           and item.content.controls[0].value == "1. Preparar alerta")
        settings = next(item for item in controls if isinstance(item, ft.Column)
                        and item.controls and item.controls[0] is preparation)

        self.assertEqual(page.theme_mode, ft.ThemeMode.DARK)
        self.assertFalse(settings.visible)
        fields["Nível de perigo"].value = "alto"
        buttons["Configurações"].on_click(None)
        self.assertTrue(settings.visible)
        buttons["Home"].on_click(None)
        self.assertFalse(settings.visible)
        self.assertEqual(fields["Nível de perigo"].value, "alto")

    def test_public_web_shows_monitoring_without_admin_data_or_tasks(self):
        page = MagicMock()
        with patch("flet_console.load_devices", side_effect=AssertionError("cadastro lido")), \
             patch("flet_console.list_dispatch_results", side_effect=AssertionError("envios lidos")):
            panel.make_main(self.path, public_web=True)(page)

        controls = list(walk(page.add.call_args.args[0]))
        buttons = {item.content: item for item in controls
                   if isinstance(item, ft.Button) and isinstance(item.content, str)}
        texts = {item.value for item in controls if isinstance(item, ft.Text)}
        self.assertEqual(set(buttons), {"Home", "Mapa", "Histórico"})
        self.assertNotIn("Envios de alertas", texts)
        self.assertNotIn("Configurações", texts)
        self.assertEqual([item.label for item in controls if isinstance(item, ft.TextField)],
                         ["Cidade ou CEP no Brasil"])
        self.assertEqual(page.run_task.call_count, 2)
        buttons["Histórico"].on_click(None)
        self.assertIn("Consulte as detecções do INPE", " ".join(
            item.value for item in controls if isinstance(item, ft.Text) and item.value))

    def test_public_place_search_clears_previous_result_and_ignores_old_response(self):
        page = MagicMock()
        panel.make_main(self.path, public_web=True)(page)
        controls = list(walk(page.add.call_args.args[0]))
        field = next(item for item in controls if isinstance(item, ft.TextField)
                     and item.label == "Cidade ou CEP no Brasil")
        button = next(item for item in controls if isinstance(item, ft.TextButton)
                      and item.content == "Buscar local")
        location_button = next(item for item in controls if isinstance(item, ft.TextButton)
                               and item.content == "Usar minha localização")
        map_button = next(item for item in controls if isinstance(item, ft.Button)
                          and item.content == "Mapa")
        status = next(item for item in controls if isinstance(item, ft.Text)
                      and item.value == "Busque uma cidade ou CEP, ou use sua localização.")

        async def search(query, results):
            field.value = query
            button.on_click(None)
            task = page.run_task.call_args.args[0]
            with patch("flet_console.search_brazilian_places", return_value=results):
                await task()

        async def scenario():
            await search("Brasília", (SearchPlace("Brasília", -15.8, -47.9),))
            self.assertIn("Brasília", status.value)
            self.assertEqual(page.run_task.call_args.args[0].__self__.initial_zoom, 3.1)
            map_button.on_click(None)
            self.assertEqual(page.run_task.call_args.args[0].__self__.initial_zoom, 4.0)
            await search("Inexistente", ())
            self.assertIn("Local não encontrado", status.value)
            self.assertFalse(any(isinstance(item, ftm.MarkerLayer) and
                                 any(isinstance(marker.content, ft.Icon) and
                                     marker.content.name == ft.Icons.PLACE
                                     for marker in item.markers)
                                 for item in controls))

            pending = asyncio.Event()

            async def fake_to_thread(_, query):
                if query == "Primeiro":
                    await pending.wait()
                    return (SearchPlace("Primeiro", -15.8, -47.9),)
                return (SearchPlace("Segundo", -3.1, -60.0),)

            with patch("flet_console.asyncio.to_thread", side_effect=fake_to_thread):
                field.value = "Primeiro"
                button.on_click(None)
                first = asyncio.create_task(page.run_task.call_args.args[0]())
                await asyncio.sleep(0)
                field.value = "Segundo"
                button.on_click(None)
                await page.run_task.call_args.args[0]()
                pending.set()
                await first
            self.assertIn("Segundo", status.value)
            self.assertNotIn("Primeiro", status.value)

            location_button.on_click(None)
            location_task = page.run_task.call_args.args[0]
            geolocator = next(call.args[0] for call in page.services.append.call_args_list
                              if isinstance(call.args[0], ftg.Geolocator))
            fake_position = MagicMock(latitude=-15.8, longitude=-47.9)
            with patch.object(geolocator, "get_current_position",
                              new=AsyncMock(return_value=fake_position)):
                await location_task()
            self.assertIn("Minha localização", status.value)

        asyncio.run(scenario())

    def test_home_shows_monitoring_sections_without_fake_data(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        controls = list(walk(page.add.call_args.args[0]))
        texts = {item.value for item in controls if isinstance(item, ft.Text)}
        region = next(item for item in controls if isinstance(item, ft.Dropdown)
                      and item.label == "Selecionar região")

        self.assertTrue({"Detecções (24 h)", "Área delimitada pelos focos (km²)", "Detecções (7 dias)",
                         "Detecções por região", "Alertas recentes",
                         "Mapa de detecções", "Condições por região"} <= texts)
        self.assertIn("Última atualização: não disponível", texts)
        self.assertIn("Nenhum alerta enviado por este painel.", texts)
        self.assertFalse(region.disabled)
        self.assertTrue(any(isinstance(item, ftm.Map) for item in controls))

    def test_weather_selection_fetches_and_displays_reference_city(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        controls = list(walk(root))
        region = next(item for item in controls if isinstance(item, ft.Dropdown)
                      and item.label == "Selecionar região")
        status = next(item for item in controls if isinstance(item, ft.Text)
                      and item.value == "Selecione uma região para consultar o clima.")
        weather = panel.RegionWeather("Centro-Oeste", "Brasília (DF)",
                                      datetime(2026, 11, 22, 12, tzinfo=timezone.utc),
                                      29, 32, 18, 7, 9)
        region.value = "Centro-Oeste"
        region.on_change(None)
        with patch("flet_console.fetch_region_weather", return_value=weather):
            asyncio.run(page.run_task.call_args.args[0](*page.run_task.call_args.args[1:]))
        self.assertIn("Open-Meteo", status.value)
        texts = {item.value for item in walk(root) if isinstance(item, ft.Text)}
        self.assertIn("Referência: Brasília (DF)", texts)
        self.assertIn("Visibilidade: 9.0 km", texts)
        self.assertEqual(load_region_weather(self.path.with_name("monitoring.sqlite3"),
                                             "Centro-Oeste"), weather)

    def test_weather_failure_keeps_last_saved_reading(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        region = next(item for item in walk(root) if isinstance(item, ft.Dropdown)
                      and item.label == "Selecionar região")
        status = next(item for item in walk(root) if isinstance(item, ft.Text)
                      and item.value == "Selecione uma região para consultar o clima.")
        weather = panel.RegionWeather("Sul", "Porto Alegre (RS)",
                                      datetime(2026, 11, 22, 12, tzinfo=timezone.utc),
                                      24, 60, 14, 4, 10)
        panel.save_region_weather(self.path.with_name("monitoring.sqlite3"), weather)
        region.value = "Sul"
        region.on_change(None)
        with patch("flet_console.fetch_region_weather", side_effect=OSError("sem conexão")):
            asyncio.run(page.run_task.call_args.args[0](*page.run_task.call_args.args[1:]))
        texts = {item.value for item in walk(root) if isinstance(item, ft.Text)}
        self.assertIn("Referência: Porto Alegre (RS)", texts)
        self.assertIn("Clima indisponível: sem conexão", status.value)
        self.assertIn("última leitura salva", " ".join(texts))

    def test_weather_cache_failure_does_not_leave_refresh_disabled(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        region = next(item for item in walk(root) if isinstance(item, ft.Dropdown)
                      and item.label == "Selecionar região")
        refresh = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                       and item.content == "Atualizar clima")
        region.value = "Norte"
        region.on_change(None)
        with patch("flet_console.load_region_weather", side_effect=sqlite3.DatabaseError("bloqueado")), \
             patch("flet_console.fetch_region_weather", side_effect=OSError("sem conexão")):
            asyncio.run(page.run_task.call_args.args[0](*page.run_task.call_args.args[1:]))
        self.assertFalse(refresh.disabled)

    def test_event_refresh_shows_estimated_area_and_opens_real_contour(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        refresh = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                       and item.content == "Atualizar eventos")
        event = panel.FireEvent(123, "Incêndio", "Ativo", "2026-11-20", "2026-11-22",
                                2.5, "MUNICÍPIO", "PA", "2026-11-22T12:00:00",
                                example_geometry())
        snapshot = panel.FireEventsSnapshot(datetime(2026, 11, 22, 12,
                                                      tzinfo=timezone.utc), (event,))
        with patch("flet_console.fetch_active_events", return_value=snapshot):
            refresh.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        texts = {item.value for item in walk(root) if isinstance(item, ft.Text)}
        self.assertIn("1", texts)
        self.assertIn("2,5", texts)
        self.assertIn("#123 · Incêndio · PA", texts)
        self.assertIn("2,5 km²", texts)
        event_row = next(item for item in walk(root) if isinstance(item, ft.Row)
                         and any(isinstance(child, ft.TextButton) and child.content == "Ver contorno"
                                 for child in item.controls))
        self.assertFalse(any(getattr(child, "expand", False) for child in event_row.controls))
        view = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                    and item.content == "Ver contorno")
        view.on_click(None)
        self.assertTrue(any("2,5 km² estimados" in item.value for item in walk(root)
                            if isinstance(item, ft.Text)))
        large_map = next(item for item in walk(root) if isinstance(item, ftm.Map)
                         and item.initial_zoom == 4.0)
        self.assertEqual(len(large_map.layers[1].polygons), 1)
        self.assertEqual(page.run_task.call_args.args[0].__name__, "center_on")
        self.assertEqual(page.run_task.call_args.args[1:],
                         (ftm.MapLatitudeLongitude(-9.5, -49.5), 8.0))

    def test_admin_registers_and_reviews_event_without_sending_alert(self):
        save_devices([{**self.devices[0], "latitude": "-9.51", "longitude": "-49.51",
                       "location_accuracy_meters": "100",
                       "location_captured_at": datetime.now(timezone.utc).isoformat()},
                      self.devices[1]], self.path)
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        event = panel.FireEvent(123, "Incêndio", "Ativo", "2026-11-20", "2026-11-22",
                                2.5, "MUNICÍPIO", "TO", "2026-11-22T12:00:00",
                                example_geometry())
        snapshot = panel.FireEventsSnapshot(datetime(2026, 11, 22, 12,
                                                      tzinfo=timezone.utc), (event,))
        refresh = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                       and item.content == "Atualizar eventos")
        with patch("flet_console.fetch_active_events", return_value=snapshot):
            refresh.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())

        add = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                   and item.content == "Cadastrar para análise")
        with patch("flet_console.send_alert_message", side_effect=AssertionError("envio indevido")):
            add.on_click(None)
            incidents = list_incidents(self.path.with_name("monitoring.sqlite3"))
            self.assertEqual(len(incidents), 1)
            self.assertEqual(incidents[0].status, "pending")
            fields = {item.label: item for item in walk(root) if isinstance(item, ft.TextField)}
            fields["Responsável pela análise"].value = "Operador de teste"
            fields["Justificativa ou evidência"].value = "Relato verificado em simulação"
            fields["Raio de aviso (km)"].value = "12,5"
            validate = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                            and item.content == "Validar")
            validate.on_click(None)
            self.assertEqual(list_incidents(self.path.with_name("monitoring.sqlite3"))[0].status,
                             "pending")
            dialog = page.show_dialog.call_args.args[0]
            confirm = next(item for item in dialog.actions if isinstance(item, ft.Button))
            confirm.on_click(None)
        reviewed = list_incidents(self.path.with_name("monitoring.sqlite3"))[0]
        self.assertEqual(reviewed.status, "validated")
        self.assertEqual(reviewed.radius_km, 12.5)
        suggest = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                       and item.content == "Selecionar aparelhos na área")
        with patch("flet_console.send_alert_message", side_effect=AssertionError("envio indevido")):
            suggest.on_click(None)
            selection_dialog = page.show_dialog.call_args.args[0]
            self.assertIn("Aparelhos sugeridos: 1", selection_dialog.content.value)
            self.assertFalse(next(item for item in walk(root) if isinstance(item, ft.Checkbox)
                                  and item.label == "Selecionar CEL-01").value)
            apply = next(item for item in selection_dialog.actions if isinstance(item, ft.Button))
            apply.on_click(None)
        self.assertTrue(next(item for item in walk(root) if isinstance(item, ft.Checkbox)
                             and item.label == "Selecionar CEL-01").value)
        self.assertFalse(next(item for item in walk(root) if isinstance(item, ft.Checkbox)
                              and item.label == "Selecionar CEL-02").value)

    def test_portuguese_number_format(self):
        self.assertEqual(panel.format_pt_br_number(4184.13, 1), "4.184,1")
        self.assertEqual(panel.format_pt_br_number(3935), "3.935")

    def test_cancelled_refresh_does_not_update_destroyed_page(self):
        for button_label, fetch_name in (("Atualizar dados", "fetch_fire_summary"),
                                         ("Atualizar eventos", "fetch_active_events")):
            with self.subTest(button_label=button_label):
                page = MagicMock()
                panel.make_main(self.path)(page)
                root = page.add.call_args.args[0]
                button = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                              and item.content == button_label)
                button.on_click(None)
                refresh = page.run_task.call_args.args[0]
                started, release = threading.Event(), threading.Event()

                def slow_fetch():
                    started.set()
                    release.wait(2)

                async def cancel_refresh():
                    with patch(f"flet_console.{fetch_name}", side_effect=slow_fetch):
                        task = asyncio.create_task(refresh())
                        self.assertTrue(await asyncio.to_thread(started.wait, 2))
                        page.update.side_effect = RuntimeError("An attempt to fetch destroyed session.")
                        task.cancel()
                        release.set()
                        with self.assertRaises(asyncio.CancelledError):
                            await task

                asyncio.run(cancel_refresh())

    def test_old_weather_request_cannot_replace_new_selection(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        region = next(item for item in walk(root) if isinstance(item, ft.Dropdown)
                      and item.label == "Selecionar região")
        started, release = threading.Event(), threading.Event()
        older = panel.RegionWeather("Norte", "Manaus (AM)",
                                    datetime(2026, 11, 22, 10, tzinfo=timezone.utc),
                                    20, 50, 10, 2, 8)
        latest = panel.RegionWeather("Norte", "Manaus (AM)",
                                     datetime(2026, 11, 22, 11, tzinfo=timezone.utc),
                                     30, 45, 15, 5, 10)

        def fetch(_):
            if not started.is_set():
                started.set()
                release.wait(2)
                return older
            return latest

        async def run_requests():
            region.value = "Norte"
            region.on_change(None)
            first = page.run_task.call_args.args
            first_task = asyncio.create_task(first[0](*first[1:]))
            self.assertTrue(await asyncio.to_thread(started.wait, 2))
            region.value = "Sul"
            region.on_change(None)
            region.value = "Norte"
            region.on_change(None)
            second = page.run_task.call_args.args
            await second[0](*second[1:])
            release.set()
            await first_task

        with patch("flet_console.fetch_region_weather", side_effect=fetch):
            asyncio.run(run_requests())
        self.assertEqual(load_region_weather(self.path.with_name("monitoring.sqlite3"),
                                             "Norte"), latest)

    def test_map_can_expand_and_return_to_home(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        expand_button = next(item for item in walk(root)
                             if isinstance(item, ft.IconButton)
                             and item.tooltip == "Abrir mapa ampliado")
        expand_button.on_click(None)
        map_panel = next(item for item in walk(root) if isinstance(item, ft.Column)
                         and any(isinstance(child, ft.Container)
                                 and isinstance(child.content, ft.Stack)
                                 and isinstance(child.content.controls[0], ftm.Map)
                                 and child.height == 520 for child in item.controls))
        self.assertTrue(map_panel.visible)
        legend = map_panel.controls[0].controls[0]
        self.assertFalse(legend.expand)
        zoom_button = next(item for item in walk(map_panel)
                           if isinstance(item, ft.IconButton) and item.tooltip == "Aproximar")
        zoom_button.on_click(None)
        self.assertEqual(page.run_task.call_args.args[0].__name__, "zoom_in")
        zoom_out_button = next(item for item in walk(map_panel)
                               if isinstance(item, ft.IconButton) and item.tooltip == "Afastar")
        zoom_out_button.on_click(None)
        self.assertEqual(page.run_task.call_args.args[0].__name__, "zoom_out")
        reset_button = next(item for item in walk(map_panel)
                            if isinstance(item, ft.IconButton) and item.tooltip == "Ver Brasil")
        reset_button.on_click(None)
        self.assertEqual(page.run_task.call_args.args[0].__name__, "center_on")
        self.assertEqual(page.run_task.call_args.args[1:],
                         (ftm.MapLatitudeLongitude(-14.2, -52.5), 4.0))
        home_button = next(item for item in walk(root)
                           if isinstance(item, ft.Button) and item.content == "Home")
        home_button.on_click(None)
        self.assertFalse(map_panel.visible)

    def test_home_map_has_usable_controls_without_trapping_page_scroll(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        maps = [item for item in walk(root) if isinstance(item, ftm.Map)]
        home_map = next(item for item in maps if item.initial_zoom == 3.1)
        large_map = next(item for item in maps if item.initial_zoom == 4.0)
        self.assertTrue(home_map.keep_alive)
        self.assertTrue(large_map.keep_alive)
        self.assertFalse(home_map.interaction_configuration.flags &
                         ftm.InteractionFlag.SCROLL_WHEEL_ZOOM)
        self.assertTrue(large_map.interaction_configuration.flags &
                        ftm.InteractionFlag.SCROLL_WHEEL_ZOOM)
        self.assertFalse(large_map.interaction_configuration.flags & ftm.InteractionFlag.ROTATE)
        for map_control in (home_map, large_map):
            options = map_control.interaction_configuration
            self.assertTrue(options.flags & ftm.InteractionFlag.PINCH_ZOOM)
            self.assertTrue(options.flags & ftm.InteractionFlag.DRAG)
            self.assertFalse(options.flags & ftm.InteractionFlag.PINCH_MOVE)
            self.assertEqual(options.pinch_zoom_win_gestures, ftm.MultiFingerGesture.PINCH_ZOOM)
            self.assertEqual(options.scroll_wheel_velocity, 0.002)
            self.assertEqual(options.cursor_keyboard_rotation_configuration.trigger_keys, [])
        home = root.content.content.controls[1].controls[1]
        for tooltip, method in (("Aproximar", "zoom_in"), ("Afastar", "zoom_out"),
                                ("Ver Brasil", "center_on")):
            button = next(item for item in walk(home) if isinstance(item, ft.IconButton)
                          and item.tooltip == tooltip)
            button.on_click(None)
            self.assertEqual(page.run_task.call_args.args[0].__name__, method)
        self.assertEqual(page.run_task.call_args.args[1:],
                         (ftm.MapLatitudeLongitude(-14.2, -52.5), 3.1))

    def test_history_filters_pages_and_exports_only_visible_filter(self):
        page = MagicMock()
        page.web = True
        panel.make_main(self.path)(page)
        root = page.add.call_args.args[0]
        history = root.content.content.controls[1].controls[3]
        section_controls = next(section.content.controls for section in history.controls
                                if isinstance(section, ft.Container) and
                                isinstance(section.content, ft.Column) and
                                section.content.controls[0].value == "Registros do INPE")
        filters = section_controls[2].controls
        table = section_controls[4].controls[0]
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        detections = tuple(FireDetection(now, "Norte" if index < 22 else "Sul", "PA", "AQUA",
                                         -3.0, -52.0) for index in range(25))
        summary = FireSummary(25, 25, {**{region: 0 for region in
                                        ("Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul")},
                                       "Norte": 22, "Sul": 3}, now, (), detections)
        refresh = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                       and item.content == "Atualizar dados")
        with patch("flet_console.fetch_fire_summary", return_value=summary), \
             patch("flet_console.fetch_nasa_comparison", return_value=NasaComparison(0, (), 0)):
            refresh.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        nav = next(item for item in walk(root) if isinstance(item, ft.Button)
                   and item.content == "Histórico")
        nav.on_click(None)
        self.assertTrue(history.visible)
        self.assertEqual(len(table.rows), 20)
        next_button = section_controls[5].controls[2]
        next_button.on_click(None)
        self.assertEqual(len(table.rows), 5)
        filters[0].value = "Sul"
        filters[0].on_select(None)
        self.assertEqual(len(table.rows), 3)
        self.assertEqual(section_controls[5].controls[1].value, "Página 1 de 1")
        with patch.object(ft.FilePicker, "save_file", new_callable=AsyncMock,
                          return_value="deteccoes_inpe.csv") as save:
            filters[2].on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        exported = save.call_args.kwargs["src_bytes"].decode("utf-8-sig")
        self.assertEqual(exported.count("\n"), 4)
        self.assertIn("Sul", exported)
        self.assertNotIn("Norte", exported)
        self.assertIn("Download CSV solicitado", section_controls[6].value)

    def test_inpe_refresh_updates_counts_and_regions_without_sending_alerts(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        controls = list(walk(page.add.call_args.args[0]))
        button = next(item for item in controls if isinstance(item, ft.TextButton)
                      and item.content == "Atualizar dados")
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        point = FirePoint(-3.0, -52.0, now)
        summary = FireSummary(12, 42, {"Norte": 20, "Nordeste": 10,
                                      "Centro-Oeste": 7, "Sudeste": 5, "Sul": 0},
                              now, (point,))
        with patch("flet_console.fetch_fire_summary", return_value=summary), \
             patch("flet_console.fetch_nasa_comparison",
                   return_value=NasaComparison(1, (point,), 10)), \
             patch("flet_console.send_alert_message") as sender:
            button.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        texts = {item.value for item in walk(page.add.call_args.args[0])
                 if isinstance(item, ft.Text)}
        self.assertIn("12", texts)
        self.assertIn("42", texts)
        self.assertIn("Fonte: INPE Programa Queimadas · detecções, não incêndios confirmados", texts)
        self.assertTrue(any("NASA FIRMS VIIRS: 1 ponto próximo" in text for text in texts))
        map_control = next(item for item in walk(page.add.call_args.args[0])
                           if isinstance(item, ftm.Map))
        self.assertEqual(len(map_control.layers[4].markers), 1)
        self.assertEqual(len(map_control.layers[3].markers), 1)
        saved = load_snapshot(self.path.with_name("monitoring.sqlite3"))
        self.assertEqual(saved.summary, summary)
        self.assertEqual(saved.comparison, NasaComparison(1, (point,), 10))
        sender.assert_not_called()

    def test_nasa_failure_preserves_inpe_counts_and_map(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        point = FirePoint(-3.0, -52.0, now)
        summary = FireSummary(1, 2, {name: 0 for name in
                              ("Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul")},
                              now, (point,))
        button = next(item for item in walk(page.add.call_args.args[0])
                      if isinstance(item, ft.TextButton) and item.content == "Atualizar dados")
        with patch("flet_console.fetch_fire_summary", return_value=summary), \
             patch("flet_console.fetch_nasa_comparison", side_effect=OSError("rede indisponível")):
            button.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        controls = list(walk(page.add.call_args.args[0]))
        texts = {item.value for item in controls if isinstance(item, ft.Text)}
        map_control = next(item for item in controls if isinstance(item, ftm.Map))
        self.assertIn("NASA FIRMS indisponível: rede indisponível", texts)
        self.assertEqual(len(map_control.layers[4].markers), 1)
        self.assertEqual(len(map_control.layers[3].markers), 0)
        saved = load_snapshot(self.path.with_name("monitoring.sqlite3"))
        self.assertEqual(saved.summary, summary)
        self.assertIsNone(saved.comparison)
        self.assertIn("rede indisponível", saved.nasa_error)

    def test_clicking_foci_updates_area_on_home_and_large_map(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        points = tuple(FirePoint(latitude, longitude, now) for latitude, longitude in
                       ((-3.0, -52.0), (-3.0, -51.95), (-2.95, -51.95), (-4.0, -50.0)))
        summary = FireSummary(4, 4, {"Norte": 4}, now, points)
        root = page.add.call_args.args[0]
        refresh = next(item for item in walk(root) if isinstance(item, ft.TextButton)
                       and item.content == "Atualizar dados")
        with patch("flet_console.fetch_fire_summary", return_value=summary), \
             patch("flet_console.fetch_nasa_comparison", return_value=NasaComparison(0, (), 0)):
            refresh.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        maps = [item for item in walk(root) if isinstance(item, ftm.Map)]
        home_map = next(item for item in maps if item.initial_zoom == 3.1)
        large_map = next(item for item in maps if item.initial_zoom == 4.0)
        area_card = next(item for item in walk(root) if isinstance(item, ft.Text)
                         and item.value == "Área delimitada pelos focos (km²)")
        area_value = next(item for item in walk(root) if isinstance(item, ft.Text)
                          and item.value == "—" and item.size == 30)
        self.assertIsNotNone(area_card)
        self.assertEqual(large_map.layers[4].markers[0].width, 30)
        large_map.layers[4].markers[0].content.on_click(None)
        self.assertNotEqual(area_value.value, "—")
        self.assertEqual(len(home_map.layers[2].polygons), 1)
        self.assertEqual(len(large_map.layers[2].polygons), 1)
        self.assertIn("não área queimada", next(item.value for item in walk(root)
                         if isinstance(item, ft.Text) and "focos a até 10 km" in item.value))
        home_map.layers[4].markers[3].content.on_click(None)
        self.assertEqual(area_value.value, "—")
        self.assertEqual(len(large_map.layers[2].polygons), 0)
        self.assertTrue(any("Sem área delimitável" in item.value for item in walk(root)
                            if isinstance(item, ft.Text)))

    def test_startup_restores_cache_when_inpe_is_unavailable(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        point = FirePoint(-3.0, -52.0, now)
        summary = FireSummary(7, 9, {"Norte": 9}, now, (point,))
        db = self.path.with_name("monitoring.sqlite3")
        snapshot_id = save_summary(db, summary)
        save_comparison(db, snapshot_id, NasaComparison(1, (point,), 3))
        page = MagicMock()
        panel.make_main(self.path)(page)
        fire_loop = page.run_task.call_args_list[-3].args[0]
        with patch("flet_console.fetch_fire_summary", side_effect=OSError("sem conexão")), \
             patch("flet_console.asyncio.sleep", new_callable=AsyncMock,
                   side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(fire_loop())
        controls = list(walk(page.add.call_args.args[0]))
        texts = {item.value for item in controls if isinstance(item, ft.Text)}
        map_control = next(item for item in controls if isinstance(item, ftm.Map))
        self.assertIn("7", texts)
        self.assertIn("9", texts)
        self.assertTrue(any("Última consulta salva:" in text for text in texts))
        self.assertEqual(len(map_control.layers[4].markers), 1)
        self.assertEqual(len(map_control.layers[3].markers), 1)

    def test_failed_local_save_keeps_fresh_inpe_data_visible(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        summary = FireSummary(5, 8, {"Norte": 8}, now)
        button = next(item for item in walk(page.add.call_args.args[0])
                      if isinstance(item, ft.TextButton) and item.content == "Atualizar dados")
        with patch("flet_console.fetch_fire_summary", return_value=summary), \
             patch("flet_console.fetch_nasa_comparison", return_value=NasaComparison(0, (), 0)), \
             patch("flet_console.save_summary", side_effect=sqlite3.OperationalError("disco cheio")):
            button.on_click(None)
            asyncio.run(page.run_task.call_args.args[0]())
        texts = {item.value for item in walk(page.add.call_args.args[0])
                 if isinstance(item, ft.Text)}
        self.assertIn("5", texts)
        self.assertIn("8", texts)
        self.assertTrue(any("não foi possível salvar localmente: disco cheio" in text
                            for text in texts))
        self.assertFalse(self.path.with_name("monitoring.sqlite3").exists())

    def test_dashboard_cards_align_rows_and_sidebar_stays_outside_scroll(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        layout = page.add.call_args.args[0].content.content
        _, content = layout.controls
        home = content.controls[1]
        chart_row, detail_row = home.controls[-3:-1]
        chart, occurrence_map = chart_row.controls
        recent_alerts, regional_weather = detail_row.controls

        self.assertIsNone(page.scroll)
        self.assertEqual(content.scroll, ft.ScrollMode.AUTO)
        self.assertEqual(home.horizontal_alignment, ft.CrossAxisAlignment.STRETCH)
        self.assertEqual(chart.col, recent_alerts.col)
        self.assertEqual(occurrence_map.col, regional_weather.col)
        self.assertEqual(chart.col, {"xs": 12, "sm": 7})
        self.assertEqual(occurrence_map.col, {"xs": 12, "sm": 5})
        self.assertEqual(chart.content.horizontal_alignment, ft.CrossAxisAlignment.STRETCH)
        self.assertEqual(occurrence_map.content.horizontal_alignment, ft.CrossAxisAlignment.STRETCH)
        self.assertEqual(occurrence_map.content.controls[-1].height -
                         chart.content.controls[-1].height, 30)

    def test_details_button_shows_model_and_last_position_without_token(self):
        devices = [{**self.devices[0], "model": "CPH2695", "latitude": "-23.5",
                    "longitude": "-46.6", "location_accuracy_meters": "20",
                    "location_captured_at": "2025-10-09T08:53:20+00:00"}]
        save_devices(devices, self.path)
        page = MagicMock()
        panel.make_main(self.path)(page)
        open_settings(page)
        button = next(item for item in walk(page.add.call_args.args[0])
                      if isinstance(item, ft.TextButton) and item.content == "Detalhes")
        button.on_click(None)
        details = page.show_dialog.call_args.args[0].content.value
        self.assertIn("OPPO A5 Pro 5G", details)
        self.assertIn("-23.5, -46.6", details)
        self.assertNotIn("token-1", details)

    def test_desktop_confirmation_sends_each_selected_phone_once(self):
        save_devices(self.devices, self.path)
        page = MagicMock()
        panel.make_main(self.path)(page)
        open_settings(page)
        root = page.add.call_args.args[0]
        controls = list(walk(root))
        fields = {field.label: field for field in controls if isinstance(field, ft.TextField)}
        buttons = {button.content: button for button in controls
                   if isinstance(button, (ft.Button, ft.TextButton)) and isinstance(button.content, str)}

        fields["Nível de perigo"].value = "alto"
        fields["Instrução para os celulares"].value = "Afastar-se da área"
        buttons["Selecionar todos visíveis"].on_click(None)
        buttons["Revisar e enviar"].on_click(None)

        dialog = page.show_dialog.call_args.args[0]
        self.assertIn("Destinatários (2)", dialog.content.value)
        self.assertNotIn("token-1", dialog.content.value)
        with patch("flet_console.send_alert_message", side_effect=["fcm-1", "fcm-2"]) as sender:
            asyncio.run(dialog.actions[-1].on_click(None))

        self.assertEqual(sender.call_count, 2)
        self.assertEqual([call.args[0] for call in sender.call_args_list], ["token-1", "token-2"])
        self.assertEqual(sender.call_args_list[0].args[1]["tipo_alerta"], "populacao")
        self.assertEqual(len({call.args[1]["receipt_id"] for call in sender.call_args_list}), 2)
        records, count = list_dispatch_results(self.path.with_name("alert_history.sqlite3"))
        self.assertEqual(count, 2)
        self.assertTrue(all(record.accepted for record in records))
        self.assertTrue(all(len(record.receipt_id) == 32 for record in records))
        self.assertEqual(records[0].instruction, "Afastar-se da área")
        history = root.content.content.controls[1].controls[3]
        sent_table = history.controls[0].content.controls[2].controls[0]
        self.assertEqual(len(sent_table.rows), 2)
        buttons["Histórico"].on_click(None)
        self.assertTrue(history.visible)
        sent_table.rows[0].cells[-1].content.on_click(None)
        details = page.show_dialog.call_args.args[0].content.value
        self.assertIn("Afastar-se da área", details)
        self.assertNotIn("token-", details)
        reopened = MagicMock()
        panel.make_main(self.path)(reopened)
        reopened_history = reopened.add.call_args.args[0].content.content.controls[1].controls[3]
        reopened_table = reopened_history.controls[0].content.controls[2].controls[0]
        self.assertEqual(len(reopened_table.rows), 2)

    def test_failed_history_write_does_not_hide_send_result(self):
        save_devices(self.devices[:1], self.path)
        page = MagicMock()
        panel.make_main(self.path)(page)
        open_settings(page)
        controls = list(walk(page.add.call_args.args[0]))
        fields = {field.label: field for field in controls if isinstance(field, ft.TextField)}
        buttons = {button.content: button for button in controls
                   if isinstance(button, (ft.Button, ft.TextButton)) and isinstance(button.content, str)}
        fields["Nível de perigo"].value = "alto"
        fields["Instrução para os celulares"].value = "Afastar-se"
        buttons["Selecionar todos visíveis"].on_click(None)
        buttons["Revisar e enviar"].on_click(None)
        dialog = page.show_dialog.call_args.args[0]
        with patch("flet_console.send_alert_message", return_value="fcm-1") as sender, \
             patch("flet_console.save_dispatch_results",
                   side_effect=sqlite3.OperationalError("disco indisponível")):
            asyncio.run(dialog.actions[-1].on_click(None))
        sender.assert_called_once()
        warning = next(item.value for item in controls if isinstance(item, ft.Text)
                       and "não foi possível gravar" in item.value)
        self.assertIn("1/1 aceito(s) pelo FCM", warning)
        self.assertFalse(self.path.with_name("alert_history.sqlite3").exists())

    def test_admin_history_shows_app_acknowledgement_from_matching_receipt(self):
        save_devices([{**self.devices[0], "cloud_uid": "uid-1"}], self.path)
        page = MagicMock()
        panel.make_main(self.path)(page)
        open_settings(page)
        root = page.add.call_args.args[0]
        controls = list(walk(root))
        fields = {item.label: item for item in controls if isinstance(item, ft.TextField)}
        buttons = {item.content: item for item in controls
                   if isinstance(item, (ft.Button, ft.TextButton)) and isinstance(item.content, str)}
        fields["Nível de perigo"].value = "alto"
        fields["Instrução para os celulares"].value = "Saia da área"
        buttons["Selecionar todos visíveis"].on_click(None)
        buttons["Revisar e enviar"].on_click(None)
        dialog = page.show_dialog.call_args.args[0]
        with patch("flet_console.send_alert_message", return_value="fcm-id"):
            asyncio.run(dialog.actions[-1].on_click(None))
        record = list_dispatch_results(self.path.with_name("alert_history.sqlite3"))[0][0]
        self.assertEqual(record.cloud_uid, "uid-1")
        buttons["Histórico"].on_click(None)
        buttons["Consultar confirmações"].on_click(None)
        refresh_receipts = page.run_task.call_args.args[0]
        with patch("flet_console.fetch_alert_receipts",
                   return_value={record.receipt_id: "acknowledged"}):
            asyncio.run(refresh_receipts())
        table = root.content.content.controls[1].controls[3].controls[0].content.controls[2].controls[0]
        self.assertEqual(table.rows[0].cells[-2].content, "OK no app")

    def test_corrupt_registry_cannot_be_overwritten_by_form(self):
        self.path.write_text("{broken", encoding="utf-8")
        page = MagicMock()
        panel.make_main(self.path)(page)
        open_settings(page)
        controls = list(walk(page.add.call_args.args[0]))
        save = next(button for button in controls if isinstance(button, ft.Button)
                    and button.content == "Salvar celular")
        save.on_click(None)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{broken")

    def test_refresh_button_imports_new_installation_without_manual_token(self):
        page = MagicMock()
        panel.make_main(self.path)(page)
        open_settings(page)
        controls = list(walk(page.add.call_args.args[0]))
        button = next(item for item in controls if isinstance(item, ft.TextButton)
                      and item.content == "Atualizar celulares")
        button.on_click(None)
        sync_cloud = page.run_task.call_args.args[0]
        remote = [{"uid": "uid-automatico", "token": "token-novo",
                   "model": "Android", "last_seen": "agora"}]
        with patch("flet_console.fetch_cloud_devices", return_value=remote):
            asyncio.run(sync_cloud())
        self.assertEqual(load_devices(self.path)[0]["token"], "token-novo")


if __name__ == "__main__":
    unittest.main()
