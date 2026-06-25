#!/usr/bin/env python3

import json
import os
import struct
import sys
BLK_FILE_PATH = r"blk00000.dat"

KNOWN_MAGICS = {
    bytes.fromhex("f9beb4d9"): "mainnet",
    bytes.fromhex("0b110907"): "testnet",
    bytes.fromhex("0a03cf40"): "signet",
    bytes.fromhex("fabfb5da"): "regtest",
}

class ParseError(Exception):
    pass


class ByteReader:
    """Последовательный читатель байтов с проверкой границ буфера."""

    def __init__(self, data: bytes, label: str = "buffer"):
        self._data = data
        self._pos = 0
        self._label = label

    def remaining(self) -> int:
        return len(self._data) - self._pos

    def tell(self) -> int:
        return self._pos

    def is_exhausted(self) -> bool:
        return self._pos >= len(self._data)

    def read(self, n: int) -> bytes:
        if n < 0:
            raise ParseError(f"[{self._label}] Отрицательный размер чтения: {n}")
        if self._pos + n > len(self._data):
            raise ParseError(
                f"[{self._label}] Нужно {n} байт по смещению {self._pos:#x}, "
                f"но доступно только {self.remaining()}"
            )
        chunk = self._data[self._pos : self._pos + n]
        self._pos += n
        return chunk

    def peek(self, n: int) -> bytes:
        if self._pos + n > len(self._data):
            raise ParseError(
                f"[{self._label}] Peek {n} байт по смещению {self._pos:#x} — выход за границы"
            )
        return self._data[self._pos : self._pos + n]

    def read_u8(self) -> int:
        return self.read(1)[0]

    def read_u16_le(self) -> int:
        return struct.unpack_from("<H", self.read(2))[0]

    def read_u32_le(self) -> int:
        return struct.unpack_from("<I", self.read(4))[0]

    def read_i32_le(self) -> int:
        return struct.unpack_from("<i", self.read(4))[0]

    def read_u64_le(self) -> int:
        return struct.unpack_from("<Q", self.read(8))[0]

def read_compact_size(reader: ByteReader) -> int:
    
    first = reader.read_u8()
    if first <= 0xFC:
        return first
    if first == 0xFD:
        return reader.read_u16_le()
    if first == 0xFE:
        return reader.read_u32_le()
    return reader.read_u64_le()

def txid_to_display(raw32: bytes) -> str:
    """Разворачивает 32 байта txid в привычный hex-формат (обратный порядок байтов)."""
    return raw32[::-1].hex()

def parse_tx_input(reader: ByteReader) -> dict:
   
    prev_txid_raw = reader.read(32)
    prev_index = reader.read_u32_le()

    script_len = read_compact_size(reader)
    reader.read(script_len)   
    reader.read_u32_le()      
    return {
        "prev_txid": txid_to_display(prev_txid_raw),
        "prev_index": prev_index,
    }

def parse_tx_output(reader: ByteReader) -> dict:
  
    value = reader.read_u64_le()
    script_len = read_compact_size(reader)
    script_pub_key = reader.read(script_len)

    return {
        "value": value,
        "scriptPubKey": script_pub_key.hex(),
    }

def skip_witness(reader: ByteReader, input_count: int) -> None:
    for _ in range(input_count):
        item_count = read_compact_size(reader)
        for _ in range(item_count):
            item_len = read_compact_size(reader)
            reader.read(item_len)

def parse_transaction(reader: ByteReader) -> dict:
   
    version = reader.read_i32_le()

    # Определяем SegWit по маркеру 0x00 + ненулевому флагу
    is_segwit = False
    if reader.remaining() >= 2:
        marker, flag = reader.peek(2)
        if marker == 0x00 and flag != 0x00:
            is_segwit = True
            reader.read(2)  # потребляем marker + flag

    input_count = read_compact_size(reader)
    if input_count == 0 and not is_segwit:
        raise ParseError(f"Транзакция без входов (non-segwit) по смещению {reader.tell():#x}")

    inputs = [parse_tx_input(reader) for _ in range(input_count)]

    output_count = read_compact_size(reader)
    outputs = [parse_tx_output(reader) for _ in range(output_count)]

    if is_segwit:
        skip_witness(reader, input_count)

    reader.read_u32_le() 

  
    return {
        "version": version,
        "input_count": input_count,
        "inputs": inputs,
        "output_count": output_count,
        "outputs": outputs,
    }


def parse_block_body(raw_body: bytes, block_index: int) -> list:
    label = f"block[{block_index}]"
    reader = ByteReader(raw_body, label)

    if reader.remaining() < 80:
        raise ParseError(
            f"[{label}] Тело блока слишком короткое для заголовка: {reader.remaining()} байт"
        )

    reader.read(80)
    tx_count = read_compact_size(reader)

    if tx_count == 0:
        raise ParseError(f"[{label}] Блок не содержит транзакций")

    transactions = []
    for tx_index in range(tx_count):
        try:
            tx = parse_transaction(reader)
            transactions.append(tx)
        except ParseError as exc:
            raise ParseError(f"[{label}] Ошибка в транзакции #{tx_index}: {exc}") from exc

    if reader.remaining() != 0:
        raise ParseError(
            f"[{label}] {reader.remaining()} лишних байт после {tx_count} транзакций"
        )

    return transactions

def parse_blk_file(data: bytes) -> dict:
    reader = ByteReader(data, "blk-file")
    all_transactions = []
    block_index = 0

    while not reader.is_exhausted():
        offset = reader.tell()

        if reader.remaining() < 8:
            raise ParseError(
                f"Неполная преамбула блока по смещению {offset:#x}: "
                f"осталось {reader.remaining()} байт"
            )
        magic = reader.read(4)
        if magic not in KNOWN_MAGICS:
            raise ParseError(f"Неизвестный magic {magic.hex()} по смещению {offset:#x}")

        block_size = reader.read_u32_le()
        if block_size == 0:
            raise ParseError(f"Нулевой размер блока по смещению {offset:#x}")
        if block_size > reader.remaining():
            raise ParseError(
                f"Блок по смещению {offset:#x} заявляет {block_size} байт, "
                f"но доступно только {reader.remaining()}"
            )

        raw_body = reader.read(block_size)

        try:
            txs = parse_block_body(raw_body, block_index)
        except ParseError as exc:
            raise ParseError(f"Блок #{block_index} по смещению {offset:#x}: {exc}") from exc

        all_transactions.extend(txs)
        block_index += 1

    if not all_transactions:
        raise ParseError("Файл не содержит ни одной транзакции")

    return {
        "transaction_count": len(all_transactions),
        "transactions": all_transactions,
    }

def main() -> int:
    if len(sys.argv) < 2:
        print("Использование: python main.py <путь к blk*.dat>", file=sys.stderr)
        return 1

    path = sys.argv[1]
    #path = BLK_FILE_PATH

    if not os.path.exists(path):
        print(f"Ошибка: файл не найден: {path}", file=sys.stderr)
        return 1

    if not os.path.isfile(path):
        print(f"Ошибка: не является файлом: {path}", file=sys.stderr)
        return 1

    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        print(f"Ошибка чтения файла: {exc}", file=sys.stderr)
        return 1

    if len(data) == 0:
        print("Ошибка: файл пустой", file=sys.stderr)
        return 1

    try:
        result = parse_blk_file(data)
    except ParseError as exc:
        print(f"Ошибка разбора: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Неожиданная ошибка: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())