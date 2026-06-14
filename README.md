# Bitcoin Block File Parser (`blk*.dat`)

Парсер бинарных файлов блокчейна Bitcoin формата `blk*.dat`. Программа читает файл, извлекает транзакции из каждого блока и выводит результат в формате JSON.

---

## Требования к среде

- **Python** версии 3.10 и выше
- Сторонние библиотеки **не требуются** — используются только стандартные модули:
  - `json` — формирование JSON-вывода
  - `struct` — разбор бинарных данных (little-endian)
  - `os` — проверка существования файла
  - `sys` — завершение с ненулевым кодом при ошибке

Установка дополнительных пакетов **не нужна**.

---

## Как запустить

### Базовый запуск

```bash
python main.py blk00000.dat
```

Вывод идёт в stdout в формате JSON (компактный, без отступов).

### Красивый вывод с отступами

```bash
python main.py blk00000.dat --pretty
```

### Сохранить результат в файл

```bash
python main.py blk00000.dat --pretty --out result.json
```

---

## Формат входных данных

**Входной файл:** бинарный файл `blk*.dat` — стандартный формат хранения блокчейна Bitcoin Core.

Файл состоит из последовательности блоков. Каждый блок имеет следующую структуру:

```
┌─────────────────────────────────────────┐
│  Magic bytes      (4 байта)             │  ← 0xD9B4BEF9 для mainnet
│  Block size       (4 байта, uint32 LE)  │  ← размер следующего блока
│  Block header     (80 байт)             │  ← версия, хеши, время, nonce
│  Tx count         (CompactSize)         │  ← количество транзакций
│  Transactions     (переменная длина)    │  ← сами транзакции
└─────────────────────────────────────────┘
```

Каждая транзакция:

```
┌──────────────────────────────────────────────────┐
│  Version          (4 байта, int32 LE)            │
│  [Marker + Flag]  (2 байта, только SegWit)       │
│  Input count      (CompactSize)                  │
│  Inputs           (переменная длина)             │
│    ├─ prev_txid   (32 байта)                     │
│    ├─ prev_index  (4 байта, uint32 LE)           │
│    ├─ scriptSig   (CompactSize + N байт)         │
│    └─ sequence    (4 байта, uint32 LE)           │
│  Output count     (CompactSize)                  │
│  Outputs          (переменная длина)             │
│    ├─ value       (8 байт, uint64 LE)            │
│    └─ scriptPubKey(CompactSize + N байт)         │
│  [Witness]        (только SegWit)                │
│  Lock time        (4 байта, uint32 LE)           │
└──────────────────────────────────────────────────┘
```


## Формат выходных данных

Программа выводит JSON следующей структуры:

```json
{
  "transaction_count": 3,
  "transactions": [
    {
      "version": 2,
      "input_count": 1,
      "inputs": [
        {
          "prev_txid": "0000000000000000000000000000000000000000000000000000000000000000",
          "prev_index": 4294967295
        }
      ],
      "output_count": 1,
      "outputs": [
        {
          "value": 625000000,
          "scriptPubKey": "41f380d368e57cf9d73eb2e1ba2f3dc4ef393abac444e25c14ec3ee4fb1ae4c7f33b9cfd70ed6d4b3640f771aaedeb0e4b838671c6ac6afaffdcd03baf459bdbd1f5ac"
        }
      ]
    }
  ]
}
```

### Описание полей вывода

| Поле | Тип | Описание |
|---|---|---|
| `transaction_count` | `int` | Общее число транзакций во всех блоках файла |
| `version` | `int` | Версия транзакции (1 или 2) |
| `input_count` | `int` | Количество входов транзакции |
| `prev_txid` | `string` | ID предыдущей транзакции в hex (64 символа). Все нули — coinbase |
| `prev_index` | `int` | Номер выхода в предыдущей транзакции. `4294967295` (0xFFFFFFFF) — coinbase |
| `output_count` | `int` | Количество выходов транзакции |
| `value` | `int` | Сумма в сатоши (1 BTC = 100 000 000 сатоши) |
| `scriptPubKey` | `string` | Скрипт условия траты в hex |

---

## Описание основных функций и классов

### Класс `ParseError`

```python
class ParseError(Exception): ...
```

Пользовательское исключение для всех ошибок разбора файла. Позволяет отделить ошибки формата данных от системных ошибок Python.

---

### Класс `ByteReader`

Последовательный читатель байтов с внутренним курсором и проверкой границ буфера.

| Метод | Описание |
|---|---|
| `__init__(data, label)` | Инициализация буфером байтов и меткой для диагностики |
| `read(n)` | Читает ровно `n` байт, сдвигает курсор. Бросает `ParseError` при выходе за границу |
| `peek(n)` | Смотрит на `n` байт вперёд без сдвига курсора |
| `read_u8()` | Читает 1 байт как `uint8` |
| `read_u16_le()` | Читает 2 байта как `uint16` little-endian |
| `read_u32_le()` | Читает 4 байта как `uint32` little-endian |
| `read_i32_le()` | Читает 4 байта как `int32` little-endian (знаковое) |
| `read_u64_le()` | Читает 8 байт как `uint64` little-endian |
| `remaining()` | Возвращает количество оставшихся байт |
| `is_exhausted()` | Возвращает `True` если байты закончились |
| `tell()` | Возвращает текущую позицию курсора |

---

### Функция `read_compact_size(reader)`

```python
def read_compact_size(reader: ByteReader) -> int
```

Декодирует число в формате CompactSize (VarInt). Читает 1 байт; если он равен 0xFD, 0xFE или 0xFF — читает дополнительные 2, 4 или 8 байт соответственно.

---

### Функция `txid_to_display(raw32)`

```python
def txid_to_display(raw32: bytes) -> str
```

Разворачивает 32 байта txid и переводит в hex-строку. Bitcoin хранит txid в little-endian, но отображает в обратном порядке — эта функция выполняет преобразование.

---

### Функция `parse_tx_input(reader)`

```python
def parse_tx_input(reader: ByteReader) -> dict
```

Разбирает один вход транзакции. Читает `prev_txid` (32 байта), `prev_index` (4 байта), пропускает `scriptSig` и `sequence`. Возвращает словарь с `prev_txid` и `prev_index`.

---

### Функция `parse_tx_output(reader)`

```python
def parse_tx_output(reader: ByteReader) -> dict
```

Разбирает один выход транзакции. Читает `value` (8 байт) и `scriptPubKey` (CompactSize + байты). Возвращает словарь с `value` и `scriptPubKey` в hex.

---

### Функция `skip_witness(reader, input_count)`

```python
def skip_witness(reader: ByteReader, input_count: int) -> None
```

Пропускает секцию witness для SegWit-транзакций (BIP-141). Для каждого входа читает количество элементов witness, затем каждый элемент (длина + байты) — всё это пропускается без сохранения.

---

### Функция `parse_transaction(reader)`

```python
def parse_transaction(reader: ByteReader) -> dict
```

Разбирает одну транзакцию целиком. Определяет формат (legacy или SegWit) по маркерным байтам `0x00` + ненулевой flag после поля версии. Возвращает словарь с `version`, `input_count`, `inputs`, `output_count`, `outputs`.

---

### Функция `parse_block_body(reader, block_index)`

```python
def parse_block_body(reader: ByteReader, block_index: int) -> list[dict]
```

Разбирает тело одного блока: читает заголовок (80 байт), затем все транзакции блока. Возвращает список транзакций.

---

### Функция `parse_blk_file(path)`

```python
def parse_blk_file(path: str) -> list[dict]
```

Главная функция разбора файла. Открывает файл, проверяет magic bytes каждого блока, читает все блоки до конца файла. Возвращает общий список всех транзакций.

---


## Примеры использования

### Пример 1 — вывод в терминал

```bash
python main.py blk00000.dat
```

```json
{
  "transaction_count": 7,
  "transactions": [
    {
      "version": 2,
      "input_count": 1,
      "inputs": [
        {
          "prev_txid": "0000000000000000000000000000000000000000000000000000000000000000",
          "prev_index": 4294967295
        }
      ],
      "output_count": 1,
      "outputs": [
        {
          "value": 625000000,
          "scriptPubKey": "41f380d368e57c..."
        }
      ]
    }
  ]
}
