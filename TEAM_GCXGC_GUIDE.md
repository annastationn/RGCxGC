# GC×GC–MS: инструкция для сотрудников

Эта инструкция относится к локальному Python-сценарию сравнения двух полных
запусков Agilent `.D`. На вход можно передать как каталоги `.D`, так и ZIP-архивы
`.D.zip`. Архивы вручную распаковывать не требуется.

## 1. Что делает программа

Для двух образцов программа автоматически:

1. читает центроидные масс-спектры Agilent;
2. строит две двумерные TIC-карты;
3. принимает максимальный TIC каждого образца за 100%;
4. строит карту относительной разности `образец 1 − образец 2`;
5. находит 10 пространственно разнесённых областей с максимальным `|ΔTIC|`;
6. сохраняет их `x`, `y`, RT1, RT2, TIC, основные `m/z` и парные масс-спектры.

Сглаживание и вычитание фона не применяются.

## 2. Требования

- 64-битная Windows 10/11, macOS или Linux;
- Python 3.11 или 3.12;
- Git;
- два архива `.D.zip` или два распакованных каталога `.D`.

Два запуска должны быть получены сопоставимым методом: период модуляции,
размер карты и координаты RT1/RT2 должны совпадать. Если сетки различаются,
программа остановится и не будет строить некорректную разность.

## 3. Установка на новый компьютер

### Windows PowerShell

```powershell
git clone https://github.com/annastationn/RGCxGC.git
cd RGCxGC

py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -r requirements-gcxgc.txt
```

### macOS или Linux

```bash
git clone https://github.com/annastationn/RGCxGC.git
cd RGCxGC

python3 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements-gcxgc.txt
```

Установка выполняется один раз. В следующих сеансах достаточно перейти в папку
проекта и активировать окружение.

Windows:

```powershell
cd C:\путь\к\RGCxGC
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
cd /путь/к/RGCxGC
source .venv/bin/activate
```

## 4. Основная команда

После активации окружения:

```bash
python scripts/run_gcxgc_comparison.py \
  "/путь/Образец 1.D.zip" \
  "/путь/Образец 2.D.zip" \
  --label1 "Образец 1" \
  --label2 "Образец 2" \
  --output "output/Образец_1_vs_Образец_2"
```

В PowerShell та же команда записывается одной строкой:

```powershell
python scripts/run_gcxgc_comparison.py "C:\GCxGC-data\Образец 1.D.zip" "C:\GCxGC-data\Образец 2.D.zip" --label1 "Образец 1" --label2 "Образец 2" --output "output\Образец_1_vs_Образец_2"
```

Нейтральный пример:

```bash
python scripts/run_gcxgc_comparison.py \
  "/путь/Sample_A.D.zip" \
  "/путь/Sample_B.D.zip" \
  --label1 "Sample A" \
  --label2 "Sample B" \
  --output "output/sample_A_vs_sample_B"
```

Порядок образцов важен: положительное `ΔTIC` и красный цвет означают, что
относительный сигнал выше в образце 1; отрицательное `ΔTIC` и синий цвет —
выше в образце 2.

## 5. Поддерживаемые команды

### Полная обработка двух образцов

Принимает два ZIP-архива или два каталога `.D`. Выполняет весь процесс:
две TIC-карты, карту разности, топ-10 областей и масс-спектры.

```bash
python scripts/run_gcxgc_comparison.py SAMPLE_1 SAMPLE_2 \
  --label1 "Sample A" --label2 "Sample B" --output OUTPUT_DIR
```

### Справка по основной команде

```bash
python scripts/run_gcxgc_comparison.py --help
```

### Только две TIC-карты и карта разности

Эта команда принимает уже распакованные каталоги `.D`. Значение
`--smooth-sigma 0` означает обработку без сглаживания.

```bash
python scripts/compare_tic_max_peak.py \
  "/путь/Sample_A.D" "/путь/Sample_B.D" \
  --sample1-label "Sample A" --sample2-label "Sample B" \
  --smooth-sigma 0 --output "output/maps_only"
```

Для отдельной визуальной версии со сглаживанием можно указать, например,
`--smooth-sigma 1.2`. Это меняет только вариант построения карт; основной
рабочий процесс запускается без сглаживания.

### Только топ-10 областей и масс-спектры

Команда принимает два распакованных каталога `.D` и создаёт таблицу координат,
RT1/RT2, основных `m/z`, карту с отмеченными точками и парные спектры.

```bash
python scripts/export_top10_delta_spectra.py \
  "/путь/Sample_A.D" "/путь/Sample_B.D" \
  --sample1-label "Sample A" --sample2-label "Sample B" \
  --output "output/top10_only"
```

### Обновление приложения

```bash
git pull
python -m pip install -r requirements-gcxgc.txt
```

## 6. Результаты

В каталоге, указанном после `--output`, появятся:

| Файл | Содержание |
|---|---|
| `01_sample1_tic_normalized_to_max.png` | TIC-карта образца 1 |
| `02_sample2_tic_normalized_to_max.png` | TIC-карта образца 2 |
| `03_relative_difference_sample1_minus_sample2.png` | карта относительной разности |
| `sample1_tic_percent_of_max.csv` | численная карта образца 1 |
| `sample2_tic_percent_of_max.csv` | численная карта образца 2 |
| `relative_difference_sample1_minus_sample2.csv` | численная карта `ΔTIC` |
| `summary.json` | параметры и максимумы нормирования |
| `top10_delta_spectra/top10_delta_points_on_heatmap.png` | топ-10 точек на карте |
| `top10_delta_spectra/top10_delta_mass_spectra.png` | парные масс-спектры |
| `top10_delta_spectra/top10_delta_points_and_spectra.csv` | итоговая таблица |
| `top10_delta_spectra/spectra_csv/` | отдельные спектры каждой точки |

Формула карты разности:

```text
ΔTIC = 100 × (TIC1 / MAX1 − TIC2 / MAX2)
```

В итоговой таблице `x` — номер столбца, `y` — номер строки, RT1 указан в
минутах, RT2 — в секундах. Идентификация химических соединений требует
отдельного библиотечного поиска; список `m/z` сам по себе не является
подтверждённым названием вещества.

## 7. Рабочий чек-лист

- [ ] Скопировать два исходных ZIP в отдельную папку с данными.
- [ ] Не менять файлы внутри каталога `.D`.
- [ ] Проверить, какой образец должен быть первым, а какой вторым.
- [ ] Активировать `.venv`.
- [ ] Запустить одну основную команду.
- [ ] Убедиться, что команда завершилась строкой `Готово. Результаты: ...`.
- [ ] Проверить три основные PNG-карты.
- [ ] Открыть CSV с топ-10 областями и проверить RT1/RT2.
- [ ] Сохранить исходные архивы, команду запуска и папку результатов.

## 8. Типичные ошибки

### `No module named ...`

Окружение не активировано или зависимости не установлены:

```bash
python -m pip install -r requirements-gcxgc.txt
```

### `Could not read Modulation Period`

В `.D` отсутствует читаемый `acqmeth.txt` или в методе не указан период
модуляции. Такой запуск нужно проверить отдельно.

### `Несопоставимые сетки`

Размеры карт, период модуляции или координаты времён различаются. Автоматически
вычитать такие карты нельзя; сначала требуется согласованное выравнивание.

### Проблемы с длинными путями в Windows

Поместить проект, например, в `C:\gcxgc`, а архивы — в `C:\gcxgc-data`.

## 9. Защита экспериментальных данных

Исходные `.D`, `.D.zip`, каталоги `input`, `output`, виртуальное окружение и
служебные файлы исключены через `.gitignore`. Их не следует добавлять в Git
вручную с флагом `-f`. В репозитории могут находиться только публичные
демонстрационные данные, входившие в исходный пакет RGCxGC; пользовательские
экспериментальные данные туда не загружаются.
