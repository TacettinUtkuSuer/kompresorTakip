# Mimari (AI'lar ve geliştiriciler için)

## 1. Süreç ve thread yapısı

```
KompresorIzleme.exe (PyInstaller, onedir, konsolsuz)  ← kullanıcının Başlangıç kısayolu (--background); servis yok
└─ run_server.py: log kur → uvicorn.run(main.app, workers=1)
   ├─ asyncio döngüsü
   │   ├─ Runtime.live_loop()       refresh_hz (vars. 5 Hz): tick() → WebSocket yayını
   │   ├─ Runtime.retention_loop()  check_interval_s (300 s): disk temizliği (thread'de)
   │   └─ HTTP / WebSocket istekleri
   └─ PlcHandler thread ("plc-reader")
       ├─ simülasyon: SimulatedPlant.read()
       ├─ notification: ADS router thread'inden callback → self._raw ; ana döngü heartbeat (read_state)
       └─ poll: read_list_by_name / read_by_name
```

Paylaşılan durum yalnız `PlcHandler.snapshot()` (kilitli derin kopya) üzerinden okunur.

## 2. Canlı veri akışı (her tick)

```
PlcHandler.snapshot()
  values: {kanal: ham×ölçek+ofset}, connected, error, mode, channel_errors …
      │  bayatlık kontrolü (snap.t çok eskiyse connected=False)
      ▼
PlotRuntime.process(snap, channels)            ← plot1 ve plot2 için ayrı ayrı
  1. sinyal rolleri → kanal değerleri: flow, p_in, p_out, temperature, temperature_out, density
  2. birimler SI'ya: p → Pa (mutlak), T → K, ρ → kg/m³, debi → kg/s veya m³/s
     p_in sinyali yoksa: harita @ref_p_in → harita tasarım basıncı → 101325 Pa
  3. DensityEngine.compute → ρ (kaynak: plc/manual/lut/ideal/fallback)
  4. thermo.compute → Pt/Ps giriş-çıkış, Mach, PR TT/TS/SS, ṁ, ṁ_corr, ρt
  5. harita koordinatı: x = map_coordinate(th, map.x_kind) ; y = th[map.y_kind] (tablo harita)
     veya basınç birimi dönüşümü (blok harita, thermo.legacy_basis = total|static)
  6. harita birimi → görüntü birimi (x_unit, y_unit)
  7. AlarmManager.evaluate(x_harita, y_harita) → surge/choke marjı ve seviye
  8. history (yılan) kuyruğuna ekle ; koşullar %2 kaydıysa geometri sürümünü artır
      ▼
Runtime.tick → CSV satırı (bağlıysa) → mesaj {type:"live", t, plc{…}, values{…}, plots{plot1{…}, plot2{…}}}
      ▼
WebSocket /ws  (yoksa GET /api/live)
      ▼
static/app.js onLive(msg)
  - geom_version değiştiyse GET /api/plot/{id}/geometry → drawBase (Plotly.react: hız çizgileri, surge/choke, kontur)
  - drawOverlay: yılan + anlık nokta <canvas> üzerine, Plotly eksen dönüşümleriyle (requestAnimationFrame)
  - okumalar, marj kutuları, alarm banner'ı, ses
```

`plots.<id>` mesaj alanları: `x, y, alarm{level,type,message,surge{margin_pct,level},choke{…}},
flow_raw, p_in_pa, p_out_pa, p_in_t_pa, p_out_t_pa, pr_tt, pr_ts, mach_in, mach_out, m_dot, m_corr,
temperature, rho_kgm3, rho_source, rho_display, geom_version, error, warning, thermo_enabled`.

## 3. Harita modeli

- `parse_map_text(text)` → içerik tablo formatıysa `TableMap`, değilse blok formatı `CompressorMap`.
- `TableMap.quantities[ad] = {unit, values, kind}`; `quantity_kind()` satır adından tür çıkarır:
  `mflow, vflow, mflow_corr, speed, speed_corr, pr_tt, pr_ts, eff, power, other`.
- `TableMap.build(view)` seçilen X/Y/grup/kontur ile `CompressorMap` üretir: ardışık aynı-RPM
  blokları hız çizgisi; tekil RPM serisi `extra` (surge/choke'a katılmaz); surge = her çizginin
  min-debi ucu, choke = max-debi ucu; `design` = çıkarılan tasarım giriş koşulları.
- `CompressorMap.converted(x_unit, y_unit, p_in, rho)` çizime hazır (görüntü birimli) geometri döner.
- `CompressorMap.x_kind / y_kind` canlı noktanın hangi thermo büyüklüğüyle eşleneceğini belirler.

## 4. Yapılandırma

Tek bir JSON (`config/active.json`); şema `storage_manager.default_config()`, doğrulama
`main.validate_config()`. Kaydetme: `PUT /api/config` (tam) veya `PATCH /api/config/plot/{id}` (kısmi).

```
plc: ams_net_id, ip, port, local_ams_net_id, read_mode(notification|poll), cycle_ms, max_delay_ms,
     heartbeat_ms, poll_ms, timeout_ms, simulate, sim_follow_maps,
     channels{ad: {symbol, plc_type, unit, scale, offset}}
plots.plot1|plot2: title, enabled, map, x_unit, y_unit,
     signals{flow, p_in, p_out, temperature, temperature_out, density}  (kanal adları)
     map_view{x, y, group, contour}       (tablo haritalar)
     thermo{enabled, p_in_type, p_out_type, t_in_type, t_out_type, d_in_mm, d_out_mm,
            gamma, r_gas, eta_est, t_ref_k, p_ref_pa, legacy_basis}
     density{mode(plc|manual|lut|ideal), manual_value, unit, lut_file, lut_pressure_unit, fallback_value}
     alarm{enabled, surge_tolerance, choke_tolerance, hysteresis}
     axis_lock{locked, x_min, x_max, y_min, y_max}, tail_length, show_eff
recording{enabled, interval_s}
retention{max_total_mb, max_age_days, check_interval_s, log_max_mb, log_backups}
ui{refresh_hz, density_display_unit}
```

`deep_merge` eksik anahtarları varsayılanla tamamlar (`channels` hariç: kanal listesi bütün olarak değişir).
Yeni ayar eklerken: `default_config` → `validate_config` → arayüz (`renderPlotSettings` / `index.html`
`data-k="..."` alanları, `bindInputs` otomatik bağlar) → test.

## 5. Dosya yerleşimi

```
Program (salt okunur)   app_info.resource_dir()   exe: C:\Program Files\KompresorIzleme\_internal
   static/, samples/
Veri (yazılabilir)      app_info.data_dir()       exe: %LOCALAPPDATA%\KompresorIzleme
   config/active.json   presets/*.json   maps/*.txt   luts/*.csv
   records/kayit_YYYYMMDD_HH.csv   logs/system.log*   logs/console.log (konsolsuz exe'nin stdout/stderr'i)
```

## 6. Ön uç (`static/app.js`)

Tek IIFE; global durum `S` (`config`, `state`, `plots[pid]`, WebSocket, polling). Önemli fonksiyonlar:
`boot` → `refreshState` → `buildPanels`; `connectWS`/`startPolling`; `onLive`; `loadGeometry` → `drawBase`;
`drawOverlay` (canvas); ayarlar: `renderSettings`, `renderChannels`, `renderPlotSettings`, `bindInputs`,
`saveConfig`, `refreshFiles`. Ayar formları dosya listesi değişmedikçe yeniden çizilmez (açık listeyi
kapatmamak için).

## 7. Windows paketleme zinciri

```
requirements.txt ─► .venv-build ─► pytest ─► PyInstaller (packaging/kompresor_izleme.spec)
                                              └► dist/KompresorIzleme/KompresorIzleme.exe + _internal/
dist/KompresorIzleme ─► Output/KompresorIzleme-tasinabilir.zip
Inno Setup (packaging/kur.iss, PrivilegesRequired=lowest) ─► Output/kur.exe
   kurulumda (yöneticisiz): çalışan exe'yi kapat (taskkill) → %LOCALAPPDATA%\Programs\KompresorIzleme'ye kopyala
              → masaüstü/Başlat/Başlangıç kısayolları (--port <p> [--background]) → exe'yi başlat → /healthz bekle
GitHub Actions: build (Windows) → claude/* ise main'e merge → main ise "son-surum" Release'i
```
Hepsi `packaging/build.ps1` ile; CI aynı betiği çalıştırır.

## 8. Genişletme tarifleri

- **Yeni sinyal rolü** (ör. ikinci çıkış basıncı): `default_config` plot `signals`, `validate_config`
  rol listesi, `PlotRuntime.process` okuma, arayüz sinyal seçicisi, CSV satırı (`tick`), test.
- **Yeni harita büyüklüğü türü:** `map_parser.quantity_kind`, gerekiyorsa `X_KINDS/Y_KINDS`,
  `thermo.map_coordinate`, `TableMap.build`, test (`test_table_map_parse`).
- **Yeni birim:** `unit_converter` tabloları + `_ALIASES`; `unit_catalog()` arayüze otomatik gider.
- **Üçüncü plot:** `PLOT_IDS` (main.py ve app.js), `default_config`, `index.html` sekmesi.
