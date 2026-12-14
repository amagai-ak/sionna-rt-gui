# sionna-rt-gui YAML設定項目一覧

`src/sionna_rt_gui/config.py` の dataclass 定義をもとに、YAML設定ファイルで
指定できる全項目をまとめたもの。

## 読み込まれる仕組み

- 設定の定義元は `src/sionna_rt_gui/config.py` の dataclass 群
  （`GuiConfig` / `AntennaArrayConfig` / `RenderingConfig` /
  `RadioMapConfig` / `PathsConfig` / `RadioDeviceConfig`）。
- `load_config()` が YAML を読み、OmegaConf で
  `OmegaConf.structured(GuiConfig)`（＝全項目のデフォルト）とマージする。
  したがって YAML には**変えたい項目だけ**書けばよい。
- デフォルトの `base.yaml` は空ファイルで、全項目デフォルト値になる。
  `example.yaml` は一部の項目だけを上書きする例。
- Enum 型の項目は `FULL`、`RAY_TRACING`、`RSS` のように**名前の文字列**で書く。
- tuple 型の項目は YAML のリスト `[x, y]` / `[x, y, z]` で書く。
- `scripts/run.py -w out.yaml`（`--write-config`）で、解決済みの全設定を
  YAML に書き出せる（`config_path` を除く）。

項目数は、トップレベル16項目＋`tx_array`/`rx_array` 各7項目＋
`rendering` 13項目＋`radio_map` 29項目＋`paths` 25項目で、計97項目
（内部用の `config_path` を除く）。`transmitters` / `receivers` の各要素は
`name` / `position` / `orientation` / `power_dbm` の4項目を持つ。

---

## 1. トップレベル（GuiConfig）

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `title` | str / `"Sionna RT"` | ウィンドウ（Polyscope）のプログラム名 |
| `log_level` | int / `20`（logging.INFO） | ログレベル。数値で指定（10=DEBUG, 20=INFO, 30=WARNING など） |
| `gui_mode` | Enum / `FULL` | GUI表示モード。`HIDDEN` / `FULL` |
| `show_polyscope_gui` | bool / `false` | Polyscope標準のパネルを表示するか |
| `show_help_window` | bool / `false` | 起動時にヘルプウィンドウを表示するか |
| `use_live_reload` | bool / `false` | 設定・コードのライブリロード。**注意**: `scripts/run.py` 経由では `--watch`/`--no-watch`（デフォルト無効）で常に上書きされるため、YAMLの値は効かない |
| `use_vsync` | bool / `true` | VSync有効化 |
| `background_color` | [float×3] / `[0.0, 0.0, 0.0]` | 背景色 RGB（各0〜1） |
| `scene_filename` | str \| null / `null` | XMLシーンファイルのパス、または組み込みシーン名。コマンドラインでシーンを指定するとそちらが優先。`null` の場合は `default_scene_filename` が使われ、`create_example_scenario` が強制的に `true` になる |
| `default_scene_filename` | str / `"simple_street_canyon_with_cars"` | `scene_filename` 未指定時に読む組み込みシーン名 |
| `create_example_scenario` | bool / `false` | 例示用の無線デバイス（Tx/Rx等）を自動配置するか。`scene_filename` が `null` の場合は `true` に上書きされる |
| `radio_material_thickness` | float \| null / `null` | 設定すると全radio materialの厚みをこの値で上書き |
| `radio_material_scattering_coefficient` | float \| null / `null` | 設定すると全radio materialの散乱係数をこの値で上書き |
| `scene_frequency_hz` | float / `6.0e9` | シーンの搬送波周波数 [Hz]（config_modで追加） |
| `transmitters` | list / `[]` | 起動時に追加する送信点のリスト（下記） |
| `receivers` | list / `[]` | 起動時に追加する受信点のリスト（下記） |

`transmitters` / `receivers` の各要素（RadioDeviceConfig）:

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `name` | str \| null / `null` | デバイス名。`null` の場合は `tx-0`、`rx-0` のように自動採番 |
| `position` | [float×3] / `[0.0, 0.0, 0.0]` | ワールド座標での位置 [m] |
| `orientation` | [float×3] / `[0.0, 0.0, 0.0]` | 向き [rad]（alpha, beta, gamma） |
| `power_dbm` | float \| null / `null` | 送信電力 [dBm]。Txのみ有効で、`null` の場合は `tx_array.txpower_dbm` を使う。Rxでは無視される |

```yaml
transmitters:
  - position: [-34.0, 13.0, 33.0]
  - name: tx-roof
    position: [10.0, 20.0, 15.0]
    power_dbm: 23.0
receivers:
  - position: [-19.0, -1.0, 13.0]
```

どちらか一方でも定義がある場合、`create_example_scenario` の例示デバイスは
追加されない（カメラのホーム位置設定は行われる）。定義したデバイスは
起動時にのみ追加され、GUIでシーンを切り替えたときには再追加されない。

内部項目 `config_path` は読み込んだ設定ファイルのパスが自動で入るもので、
YAMLに書いても上書きされる（実質指定不可）。

## 2. `tx_array` / `rx_array`（AntennaArrayConfig）

Tx側・Rx側で同じ項目を持つ平面アレーの設定。

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `num_rows` | int / `1` | 素子行数 |
| `num_cols` | int / `1` | 素子列数 |
| `vertical_spacing` | float / `0.5` | 垂直方向の素子間隔（波長単位、Sionna PlanarArrayの仕様） |
| `horizontal_spacing` | float / `0.5` | 水平方向の素子間隔（波長単位） |
| `pattern_i` | int / `iso` に対応する番号 | アンテナパターン。**名前ではなく** `antenna_pattern_registry.list()` のインデックス番号で指定する。config_modではカスタムの `gaussian45` も登録される。番号は登録順に依存するので注意 |
| `polarization_i` | int / `V` に対応する番号 | 偏波。こちらも `polarization_registry.list()` のインデックス番号 |
| `txpower_dbm` | float / `23.0` | Tx電力 [dBm]（config_modで追加）。実際に使われるのは `tx_array` 側のみで、`rx_array.txpower_dbm` は未使用 |

## 3. `rendering`（RenderingConfig）

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `mode` | Enum / `RAY_TRACING` | 描画モード。`RASTERIZATION` / `RAY_TRACING`。CUDAが使えない環境では起動時に `RASTERIZATION` へ強制変更される |
| `default_resolution` | [int, int] / `[1920, 1080]` | 起動時のウィンドウ解像度（DPIスケーリング前） |
| `current_resolution` | [int, int] / `[1920, 1080]` | 現在のウィンドウ解像度。起動時に実ウィンドウサイズで上書きされるため、YAML指定は実質無効 |
| `relative_resolution` | float / `0.5` | レイトレーシング描画の相対解像度（0.1〜1.0に丸められる） |
| `spp_per_frame` | int / `8` | 1フレームあたりのサンプル数（spp） |
| `max_accumulated_spp` | int / `256` | 蓄積sppの上限 |
| `use_denoiser` | bool / `true` | OptiXデノイザを使うか（CUDA環境のみ） |
| `envmap` | str \| null / 同梱の `teufelsberg_ground_2_1k.exr` | 環境マップのファイルパス。`null` も可 |
| `envmap_factor` | float / `1.0` | 環境マップの明るさ係数 |
| `envmap_rotation_deg` | float / `-60` | 環境マップの垂直軸まわり回転 [度] |
| `slice_plane_normal` | [float×3] / `[0, 0, -1]` | スライス平面の法線ベクトル |
| `slice_plane_position` | [float×3] \| null / `null` | スライス平面の位置。`null` ならシーンbboxのz中心 |
| `default_slice_plane_enabled` | bool / `true` | 起動時にスライス平面を有効にするか（ラスタライズ時のみ実際に有効） |

## 4. `radio_map`（RadioMapConfig）

### 計算まわり

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `auto_update` | bool / `true` | 変更時に自動で再計算するか |
| `accumulate_max_samples_per_tx` | int / `10000000000`（1e10） | Txあたり蓄積サンプル数の上限 |
| `center` | [float×3] \| null / `null` | 測定面の中心座標。`null` はSionna側デフォルト |
| `orientation` | [float×3] \| null / `null` | 測定面の向き |
| `size` | [float, float] \| null / `null` | 測定面のサイズ |
| `cell_size` | [float, float] / `[1.0, 1.0]` | セルサイズ [m] |
| `measurement_surface` | str \| null / `null` | 測定面として使うシーンオブジェクト名 |
| `log_samples_per_it` | float / `8.0` | 1イテレーションのサンプル数の常用対数（10^8サンプルをTx数で割って使う） |
| `max_depth` | int / `5` | 相互作用の最大深さ |
| `los` | bool / `true` | 直接波（LOS）を計算するか |
| `specular_reflection` | bool / `true` | 鏡面反射 |
| `diffuse_reflection` | bool / `true` | 拡散反射 |
| `refraction` | bool / `true` | 屈折（透過） |
| `diffraction` | bool / `false` | 回折 |
| `edge_diffraction` | bool / `false` | エッジ回折 |
| `diffraction_lit_region` | bool / `true` | 回折の照射領域側も計算するか |

### 表示まわり

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `metric` | Enum / `PATH_GAIN` | 表示指標。`PATH_GAIN` / `RSS` / `SINR`（config_modで追加） |
| `color_map` | str / `"viridis"` | matplotlibのカラーマップ名。GUIの候補は `_r` で終わる名前を除いた一覧なので、`viridis_r` のような名前を指定すると起動時にエラーになる |
| `use_alpha` | bool / `true` | アルファ（透明度）を使うか。**注意**: 起動時に「デバイス直接更新が可能なら無効」という形で上書きされる |
| `opacity` | float / `1.0` | ラジオマップ全体の不透明度（0.0=透明〜1.0=不透明）。GUIのOpacityスライダーでも調整可能。デバイス直接更新時も有効 |
| `display_radius_min` | float / `1.0` | Tx/Rxマーカー球の最小表示半径 [m]（config_modで追加） |
| `vmin` | float / `-150` | カラースケール下限 [dB] |
| `vmax` | float / `-50` | カラースケール上限 [dB] |
| `color_step_db` | float / `5.0` | 階段状表示の色ビンの幅 [dB]。ビンは `vmin` から刻まれる。`0` 以下で従来の連続グラデーション。カラーバーも同じビンで表示される |
| `show_contours` | bool / `true` | 等高線を表示するか |
| `contour_step_db` | float / `10.0` | 等高線の間隔 [dB]。`vmin` からこの間隔のレベルを横切る場所に白い線が描かれる |
| `show_probe` | bool / `true` | マウスを重ねた場所のラジオマップ値をツールチップ表示するか（値・ビン範囲・最強のTx・座標）。建物に遮られた場所では表示されない（Slice plane有効時は遮蔽判定をしない）。透視投影時のみ |
| `show_colorbar` | bool / `true` | カラーバー表示 |
| `use_direct_update_from_device` | bool / `true` | GPUから直接テクスチャを更新するか（CUDA環境のみ有効） |

## 5. `paths`（PathsConfig）

### 経路計算まわり

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `auto_update` | bool / `true` | 変更時に自動で再計算するか |
| `display_radius_min` | float / `0.3` | 経路カーブの最小表示半径 [m]（config_modで追加） |
| `min_update_delay_s` | float / `0.0` | 経路再計算の最小間隔 [秒]。アニメーション中のGPU負荷低減用（config_modで追加） |
| `accumulate_max_samples_per_src` | int / `1000000000`（1e9） | **現状コード中で未使用** |
| `max_depth` | int / `5` | 相互作用の最大深さ |
| `max_num_paths_per_src` | int / `1000000` | 送信源あたりの最大経路数 |
| `samples_per_src` | int / `1000000` | 送信源あたりのサンプル数 |
| `synthetic_array` | bool / `true` | synthetic array近似を使うか |
| `los` | bool / `true` | 直接波（LOS） |
| `specular_reflection` | bool / `true` | 鏡面反射 |
| `diffuse_reflection` | bool / `false` | 拡散反射 |
| `refraction` | bool / `false` | 屈折（透過） |
| `diffraction` | bool / `false` | 回折 |
| `edge_diffraction` | bool / `false` | エッジ回折 |
| `diffraction_lit_region` | bool / `false` | 回折の照射領域側も計算するか |

### CIRまわり

| 項目 | 型 / デフォルト | 意味・備考 |
|---|---|---|
| `compute_cir` | bool / `false` | 経路更新時にCIR/タップを計算するか |
| `num_taps` | int / `10` | **現状コード中で未使用** |
| `fft_size` | int / `512` | 帯域幅の計算に使用（bandwidth = fft_size × subcarrier_spacing） |
| `subcarrier_spacing` | float / `30000` | サブキャリア間隔 [Hz]。帯域幅と sampling_frequency（＝この値そのもの）の両方に使われる |
| `l_min` | int / `0` | タップの最小遅延インデックス |
| `l_max` | int / `100` | タップの最大遅延インデックス |
| `num_time_steps` | int / `1` | 時間ステップ数 |
| `normalize` | bool / `false` | タップを正規化するか |
| `normalize_delays` | bool / `true` | 遅延を正規化するか |
| `snr_offset_db` | float / `-50` | **現状コード中で未使用** |

---

## 書き方の例

```yaml
scene_frequency_hz: 2.4e9
gui_mode: FULL
background_color: [0.05, 0.05, 0.05]

tx_array:
  num_rows: 4
  num_cols: 4
  vertical_spacing: 0.5
  horizontal_spacing: 0.5
  txpower_dbm: 23.0

rendering:
  mode: RAY_TRACING
  max_accumulated_spp: 128

radio_map:
  metric: RSS
  cell_size: [0.5, 0.5]
  color_map: "plasma"
  vmin: -120
  vmax: -50
  color_step_db: 5.0
  show_contours: true
  contour_step_db: 10.0
  display_radius_min: 0.3

paths:
  max_depth: 5
  display_radius_min: 0.01
  min_update_delay_s: 0.1
```

## 注意点まとめ（YAMLに書いても効かない／上書きされるもの）

- `config_path`: 読み込んだパスで上書きされる。
- `use_live_reload`: `scripts/run.py` の `--watch` オプションで上書きされる。
- `rendering.current_resolution`: 起動時の実ウィンドウサイズで上書きされる。
- `rendering.mode`: CUDAが無い環境では `RASTERIZATION` に強制される。
- `radio_map.use_alpha`: デバイス直接更新が可能な環境では無効化される。
- `scene_filename: null` のとき `create_example_scenario` は `true` に強制される。
- `rx_array.txpower_dbm`、`paths.accumulate_max_samples_per_src`、
  `paths.num_taps`、`paths.snr_offset_db` は現状未使用。
- `pattern_i` / `polarization_i` は名前ではなくレジストリの番号指定。
