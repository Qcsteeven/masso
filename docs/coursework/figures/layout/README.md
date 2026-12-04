# Перекомпоновка исходных схем МАССО

Для 19 рисунков файл `compact.py` размещает исходные ячейки draw.io на одном листе А4. Для контекстных схем (7, 8), генерации сценария (13), дерева экранов (30) и развёртывания (39) заданы собственные координаты узлов и маршруты связей. В диаграммах выполнения и отчётности (15, 25) длинные операции разнесены внутри своих дорожек. Для остальных однолистовых схем скрипт использует пропорции печатного листа, измеряет надписи шрифтом Times New Roman и подбирает размеры блоков и подписей с учётом соседних элементов.

На рисунках 16 и 17 файл `reflow.py` переносит последовательности между сообщениями и повторяет линии жизни на следующем листе. Логическая модель данных (32) сгруппирована по предметным областям. Координаты таблиц и маршруты внешних ключей для связанных групп вычисляет Eclipse Layout Kernel. У каждого из этих трёх рисунков три листа. [Репозиторий elkjs](https://github.com/kieler/elkjs)

Печатные исходники готовит `lettering.py`. Он сохраняет направление и концы каждой связи, выравнивает сегменты по горизонтали и вертикали и подбирает место для подписей рядом с линиями. Для рисунков 7, 8 и 18 маршруты заданы отдельно. Внутри листа у основного текста один кегль Times New Roman. Для составных рисунков учтён масштаб вставки каждого листа в DOCX.

## Повторная сборка

Из корня репозитория выполните команды в пустую папку вывода. Для измерения кириллических надписей укажите пути к обычному и полужирному Times New Roman. В примере используются шрифты Windows через WSL. Для расчёта модели данных нужны Node.js 18 или новее и npm.

```bash
npm ci --prefix docs/coursework/figures/layout
uv run --no-project --with pymupdf python docs/coursework/figures/layout/compact.py \
  /tmp/masso-base-drawio --font /mnt/c/Windows/Fonts/times.ttf \
  --bold-font /mnt/c/Windows/Fonts/timesbd.ttf
python3 docs/coursework/figures/layout/reflow.py /tmp/masso-base-drawio
uv run --no-project --with pymupdf python docs/coursework/figures/layout/lettering.py \
  /tmp/masso-base-drawio /tmp/masso-print-drawio --font /mnt/c/Windows/Fonts/times.ttf
mkdir -p /tmp/masso-print-png
drawio --export --format png --scale 4 --border 4 \
  --output /tmp/masso-print-png /tmp/masso-print-drawio
```

Для проверки стрелок экспортируйте те же листы в SVG с резервными растровыми копиями надписей (стандартный экспорт draw.io Desktop). Скрипт проверяет направления сегментов и видимую длину линии у наконечника. Он накладывает отрисованные линии и наконечники на пиксели букв каждого текстового объекта в четырёхкратном масштабе.

```bash
mkdir -p /tmp/masso-print-svg
drawio --export --format svg --border 4 \
  --output /tmp/masso-print-svg /tmp/masso-print-drawio
uv run --no-project --with pymupdf --with numpy python docs/coursework/figures/layout/check_print.py \
  /tmp/masso-print-drawio /tmp/masso-print-svg
```

В Windows для экспорта используется команда `draw.io.exe` с теми же аргументами. В каталоге для каждого листа даны PNG и редактируемый исходник, в конце каталога приведены полные версии схем до перекомпоновки. [Каталог рисунков записки](../README.md)
