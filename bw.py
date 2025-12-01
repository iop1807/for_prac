# Номера: 1; 2; 3; 4; 5; 9
import csv
import pickle
from datetime import datetime

# служебные функции

def _resolve_col(table, column):
    """
    Определяет индекс столбца в таблице по номеру или имени.

    :param table: таблица в формате dict с ключами "headers" и "rows"
    :param column: номер столбца (int) или имя столбца (str)
    :return: индекс столбца (int)
    :raises IndexError: если номер столбца вне диапазона
    :raises KeyError: если имя столбца не найдено
    :raises ValueError: если тип идентификатора некорректен
    """
    if isinstance(column, int):
        if 0 <= column < len(table["headers"]):
            return column
        raise IndexError("Нет столбца с номером %s" % column)
    if isinstance(column, str):
        if column in table["headers"]:
            return table["headers"].index(column)
        raise KeyError("Нет столбца с именем %r" % column)
    raise ValueError("Некорректный идентификатор столбца")


def _resolve_type(t):
    """
    Преобразует строковое обозначение типа или сам тип
    в корректный объект типа Python.

    Поддерживаемые строковые типы: "int", "float", "bool", "str", "date", "datetime".

    :param t: тип (type) или строка с названием типа
    :return: объект типа (type)
    :raises ValueError: при неподдерживаемом типе
    """
    if isinstance(t, type):
        return t
    if isinstance(t, str):
        m = {
            "int": int, "float": float, "bool": bool,
            "str": str, "date": datetime, "datetime": datetime
        }
        if t.lower() in m:
            return m[t.lower()]
    raise ValueError("Неподдерживаемый тип столбца: %r" % (t,))


def _cast_value(value, t, date_fmt="%Y-%m-%d"):
    """
    Приводит значение к указанному типу.

    Поддерживаемые типы: str, int, float, bool, datetime.
    Пустые строки и None приводятся к None.

    :param value: исходное значение
    :param t: объект типа (type)
    :param date_fmt: формат даты для datetime.strptime
    :return: значение приведённого типа
    :raises ValueError: при невозможности преобразования или неподдерживаемом типе
    """
    if value is None:
        return None
    if value == "":
        return None
    if t is str:
        return str(value)
    if t is int:
        return int(value)
    if t is float:
        return float(value)
    if t is bool:
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in ("1", "true", "t", "yes", "y"):
            return True
        if s in ("0", "false", "f", "no", "n"):
            return False
        raise ValueError("Нельзя преобразовать %r в bool" % value)
    if t is datetime:
        if isinstance(value, datetime):
            return value
        return datetime.strptime(str(value), date_fmt)
    raise ValueError("Неподдерживаемый тип: %r" % (t,))


def detect_types(table, date_fmt="%Y-%m-%d", sample_size=100):
    """
    Автоматически определяет типы столбцов по данным.

    Для каждого столбца просматриваются не более sample_size непустых значений
    и делается попытка привести их к int, float, datetime.
    Если все значения приводятся к int, и они только 0/1 — тип bool.
    Если ничего не подошло — тип str.

    :param table: таблица с ключами "headers" и "rows"
    :param date_fmt: формат даты для проверки datetime
    :param sample_size: максимальное количество проверяемых значений в столбце
    :return: словарь {индекс_столбца: тип}
    """
    types = {}
    rows = table["rows"]
    ncols = len(table["headers"])
    for c in range(ncols):
        # собираем не пустые значения
        col_vals = []
        for r in rows:
            v = r[c]
            if v not in (None, ""):
                col_vals.append(str(v))
            if len(col_vals) >= sample_size:
                break
        if not col_vals:
            types[c] = str
            continue

        def can_cast(func):
            try:
                for v in col_vals:
                    func(v)
                return True
            except Exception:
                return False# int / bool
        if can_cast(int):
            ints = [int(v) for v in col_vals]
            if all(v in (0, 1) for v in ints):
                types[c] = bool
            else:
                types[c] = int
            continue
        # float
        if can_cast(float):
            types[c] = float
            continue
        # datetime
        try:
            for v in col_vals:
                datetime.strptime(v, date_fmt)
            types[c] = datetime
            continue
        except Exception:
            pass
        # по умолчанию
        types[c] = str
    return types


def _apply_types(table, date_fmt="%Y-%m-%d"):
    """
    Применяет столбцовые типы из table['types'] ко всем значениям таблицы.

    Значения в каждой строке приводятся к указанному типу с помощью _cast_value.

    :param table: таблица с ключами "headers", "rows" и "types"
    :param date_fmt: формат даты для datetime-значений
    """
    types = table.get("types", {})
    for c, t in types.items():
        t = _resolve_type(t)
        for r in table["rows"]:
            r[c] = _cast_value(r[c], t, date_fmt)
    table["types"] = {c: _resolve_type(t) for c, t in types.items()}


# загрузка / сохранение CSV
def load_table_csv(filename, *more_files, auto_types=False,
                   date_fmt="%Y-%m-%d", delimiter=","): 
    """
    Загружает одну или несколько CSV-таблиц в единую структуру.

    Проверяет совпадение заголовков во всех файлах.
    Пустые ячейки преобразуются в None.
    При auto_types=True производится автоопределение типов столбцов.

    :param filename: имя первого CSV-файла
    :param more_files: дополнительные файлы для склейки
    :param auto_types: флаг автоматического определения типов
    :param date_fmt: формат дат при автоопределении и приведении
    :param delimiter: разделитель столбцов в CSV
    :return: таблица в виде dict: {"headers": [...], "rows": [...], "types": {...}}
    :raises FileNotFoundError: если файл не найден
    :raises ValueError: при пустом файле или несовпадающих заголовках
    """
    files = (filename,) + more_files
    headers = None
    rows = []
    for name in files:
        try:
            with open(name, encoding="UTF-8", newline="") as f:
                reader = csv.reader(f, delimiter=delimiter)
                all_rows = list(reader)
        except FileNotFoundError:
            raise FileNotFoundError("Файл не найден: %s" % name)
        if not all_rows:
            raise ValueError("Пустой CSV-файл: %s" % name)
        h = all_rows[0]
        if headers is None:
            headers = h
        elif h != headers:
            raise ValueError("Несовпадающие заголовки в файле %s" % name)
        for row in all_rows[1:]:
            if len(row) != len(headers):
                raise ValueError("Неверная длина строки в файле %s: %r" % (name, row))
            # пустые ячейки -> None
            rows.append([cell if cell != "" else None for cell in row])
    table = {"headers": headers, "rows": rows, "types": {}}
    if auto_types:
        table["types"] = detect_types(table, date_fmt)
        _apply_types(table, date_fmt)
    return table


def save_table_csv(table, filename, max_rows=None,
                   date_fmt="%Y-%m-%d", delimiter=","): #1 задание
    """
    Сохраняет таблицу в CSV-файл (или несколько файлов).

    Если max_rows задан и количество строк больше max_rows,
    таблица разбивается на несколько файлов с суффиксом _partN.

    :param table: таблица в формате dict
    :param filename: имя выходного файла
    :param max_rows: максимальное количество строк в одном файле (или None)
    :param date_fmt: формат вывода дат для столбцов типа datetime
    :param delimiter: разделитель столбцов
    :raises ValueError: если max_rows неположителен
    """
    if max_rows is not None and max_rows <= 0:
        raise ValueError("max_rows должен быть положительным")
    rows = table["rows"]
    headers = table["headers"]
    types = table.get("types", {})
    # подготовка частей
    parts = []
    if max_rows is None or len(rows) <= max_rows:parts = [(filename, rows)]
    else:
        base, dot, ext = filename.partition(".")
        if not dot:
            ext = "csv"
        for i in range(0, len(rows), max_rows):
            part = rows[i:i + max_rows]
            num = i // max_rows + 1
            name = f"{base}_part{num}.{ext}"
            parts.append((name, part))
    # запись
    for name, part_rows in parts:
        with open(name, "w", encoding="UTF-8", newline="") as f:
            w = csv.writer(f, delimiter=delimiter)
            w.writerow(headers)
            for r in part_rows:
                out = []
                for c, v in enumerate(r):
                    if v is None:
                        out.append("")
                    else:
                        t = types.get(c, str)
                        if t is datetime:
                            out.append(v.strftime(date_fmt))
                        else:
                            out.append(str(v))
                w.writerow(out)


# загрузка / сохранение pickle
def load_table_pickle(filename, *more_files, auto_types=False, date_fmt="%Y-%m-%d"):
    """
    Загружает одну или несколько таблиц из pickle-файлов.

    Каждый файл должен содержать dict с ключами "headers" и "rows".
    Заголовки во всех файлах должны совпадать.
    Типы столбцов берутся из первого файла (если есть).

    :param filename: имя первого pickle-файла
    :param more_files: дополнительные файлы
    :param auto_types: если True — типы определяются заново по данным
    :param date_fmt: формат дат при приведении
    :return: объединённая таблица в формате dict
    :raises ValueError: при некорректном объекте или несовпадающих заголовках
    """
    files = (filename,) + more_files
    headers = None
    rows = []
    types = {}
    for name in files:
        with open(name, "rb") as f:
            obj = pickle.load(f)
        if not isinstance(obj, dict) or "headers" not in obj or "rows" not in obj:
            raise ValueError("Некорректный объект в pickle-файле %s" % name)
        if headers is None:
            headers = obj["headers"]
            types = obj.get("types", {})
        elif obj["headers"] != headers:
            raise ValueError("Несовпадающие заголовки в pickle-файле %s" % name)
        rows.extend(obj["rows"])
    table = {"headers": headers, "rows": rows, "types": types}
    if auto_types:
        table["types"] = detect_types(table, date_fmt)
        _apply_types(table, date_fmt)
    else:
        if table["types"]:
            _apply_types(table, date_fmt)
    return table


def save_table_pickle(table, filename, max_rows=None): #2 задание
    """
    Сохраняет таблицу в pickle-файл (или несколько файлов).

    Если max_rows задан и строк больше max_rows,
    таблица разбивается на несколько файлов с суффиксом _partN.

    :param table: таблица в формате dict
    :param filename: имя выходного pickle-файла
    :param max_rows: максимальное количество строк в одном файле
    :raises ValueError: если max_rows неположителен
    """
    if max_rows is not None and max_rows <= 0:
        raise ValueError("max_rows должен быть положительным")
    rows = table["rows"]
    if max_rows is None or len(rows) <= max_rows:
        parts = [(filename, rows)]
    else:
        base, dot, ext = filename.partition(".")
        if not dot:
            ext = "pkl"
        parts = []
        for i in range(0, len(rows), max_rows):
            part = rows[i:i + max_rows]
            num = i // max_rows + 1
            name = f"{base}_part{num}.{ext}"
            parts.append((name, part))
    for name, part_rows in parts:
        obj = {
            "headers": table["headers"],
            "rows": part_rows,
            "types": table.get("types", {})
        }
        with open(name, "wb") as f:
            pickle.dump(obj, f)


# сохранение в текстовый файл
def save_table_text(table, filename):
    """
    Сохраняет таблицу в обычный текстовый файл
    с простым выравниванием столбцов по ширине.

    :param table: таблица в формате dict
    :param filename: имя текстового файла
    """
    with open(filename, "w", encoding="UTF-8") as f:
        headers = table["headers"]
        rows = table["rows"]
        # простое выравнивание
        widths = [len(str(h)) for h in headers]
        for r in rows:
            for i, v in enumerate(r):
                widths[i] = max(widths[i], len(str(v)))

        def fmt(row):
            return " | ".join(str(v).ljust(widths[i]) for i, v in enumerate(row))

        f.write(fmt(headers) + "\n")
        f.write("-" * (sum(widths) + 3 * (len(widths)-1)) + "\n")
        for r in rows:
            f.write(fmt(r) + "\n")


# базовые операции над таблицами
def get_rows_by_number(table, start, stop=None, copy_table=False):
    """
    Возвращает подтаблицу по диапазону номеров строк.

    :param table: исходная таблица
    :param start: начальный индекс (включительно)
    :param stop: конечный индекс (не включая), если None — берётся start+1
    :param copy_table: если True — строки копируются (а не ссылаются)
    :return: новая таблица с выбранными строками
    :raises ValueError: при некорректном диапазоне
    """
    rows = table["rows"]
    if stop is None:
        stop = start + 1
    if not (0 <= start < len(rows)) or not (0 < stop <= len(rows)) or start >= stop:
        raise ValueError("Некорректный диапазон строк")
    slice_rows = rows[start:stop]
    if copy_table:
        slice_rows = [r[:] for r in slice_rows]
    return {
        "headers": table["headers"],
        "rows": slice_rows,
        "types": table.get("types", {}).copy()
    }


def get_rows_by_index(table, *values, copy_table=False):
    """
    Возвращает строки, у которых значение в первом столбце
    совпадает с одним из переданных values.

    :param table: исходная таблица
    :param values: значения индекса (первого столбца), по которым ведётся поиск
    :param copy_table: если True — строки копируются
    :return: новая таблица с найденными строками
    :raises ValueError: если не передано ни одного значения
    """
    if not values:
        raise ValueError("Нужно передать хотя бы одно значение индекса")
    rows = [r for r in table["rows"] if r and r[0] in values]
    if copy_table:
        rows = [r[:] for r in rows]
    return {
        "headers": table["headers"],
        "rows": rows,
        "types": table.get("types", {}).copy()
    }


def get_column_types(table, by_number=True):
    """
    Возвращает типы столбцов таблицы.

    :param table: таблица
    :param by_number: если True — ключами будут номера столбцов,
                      если False — имена столбцов
    :return: словарь типов столбцов
    """
    types = table.get("types", {})
    if not types:
        # по умолчанию считаем все str
        types = {i: str for i in range(len(table["headers"]))}
    if by_number:
        return dict(types)
    else:
        return {table["headers"][i]: t for i, t in types.items()}


def set_column_types(table, types_dict, by_number=True, date_fmt="%Y-%m-%d"):
    """
    Устанавливает типы столбцов и приводит значения к указанным типам.

    :param table: таблица
    :param types_dict: словарь {индекс/имя: тип}
    :param by_number: если True — ключи в types_dict считаются индексами,
                      если False — именами столбцов
    :param date_fmt: формат дат для столбцов типа datetime
    """
    if "types" not in table:
        table["types"] = {}
    for key, t in types_dict.items():
        if by_number:
            idx = key
        else:
            idx = _resolve_col(table, key)
        t = _resolve_type(t)
        table["types"][idx] = t
        for r in table["rows"]:
            r[idx] = _cast_value(r[idx], t, date_fmt)


def get_values(table, column=0):
    """
    Возвращает список значений указанного столбца.

    :param table: таблица
    :param column: индекс или имя столбца
    :return: список значений
    """
    idx = _resolve_col(table, column)
    t = table.get("types", {}).get(idx, str)
    return [_cast_value(r[idx], t) for r in table["rows"]]


def get_value(table, column=0):
    """
    Возвращает одно значение из таблицы с одной строкой.:param table: таблица, содержащая ровно одну строку
    :param column: индекс или имя столбца
    :return: значение из единственной строки
    :raises ValueError: если строк не ровно одна
    """
    if len(table["rows"]) != 1:
        raise ValueError("get_value работает только для таблицы с одной строкой")
    return get_values(table, column)[0]


def set_values(table, values, column=0):
    """
    Устанавливает значения для всего столбца.

    :param table: таблица
    :param values: список новых значений (длина = числу строк)
    :param column: индекс или имя столбца
    :raises ValueError: если длина values не совпадает с числом строк
    """
    idx = _resolve_col(table, column)
    rows = table["rows"]
    if len(values) != len(rows):
        raise ValueError("Длина values должна совпадать с количеством строк")
    t = table.get("types", {}).get(idx, str)
    for i, v in enumerate(values):
        rows[i][idx] = _cast_value(v, t)


def set_value(table, value, column=0):
    """
    Устанавливает значение в указанном столбце для таблицы с одной строкой.

    :param table: таблица с одной строкой
    :param value: новое значение
    :param column: индекс или имя столбца
    :raises ValueError: если строк больше или меньше одной
    """
    if len(table["rows"]) != 1:
        raise ValueError("set_value работает только для таблицы с одной строкой")
    set_values(table, [value], column)


def print_table(table):
    """
    Печатает таблицу в консоль с простым выравниванием столбцов.

    :param table: таблица в формате dict
    """
    headers = table["headers"]
    rows = table["rows"]
    widths = [len(str(h)) for h in headers]
    for r in rows:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], len(str(v)))

    def fmt(row):
        return " | ".join(str(v).ljust(widths[i]) for i, v in enumerate(row))

    print(fmt(headers))
    print("-" * (sum(widths) + 3 * (len(widths)-1)))
    for r in rows:
        print(fmt(r))


# concat / split

def concat(table1, table2):
    """
    Склеивает две таблицы по строкам.

    Заголовки и типы столбцов должны совпадать.

    :param table1: первая таблица
    :param table2: вторая таблица
    :return: новая таблица, содержащая строки обеих
    :raises ValueError: при разных заголовках или типах столбцов
    """
    if table1["headers"] != table2["headers"]:
        raise ValueError("Нельзя склеить таблицы с разными заголовками")
    if table1.get("types", {}) != table2.get("types", {}):
        raise ValueError("Нельзя склеить таблицы с разными типами столбцов")
    return {
        "headers": table1["headers"],
        "rows": table1["rows"] + table2["rows"],
        "types": table1.get("types", {}).copy()
    }


def split(table, row_number):
    """
    Разделяет таблицу на две части по номеру строки.

    Первая часть содержит строки до row_number,
    вторая — строки от row_number до конца.

    :param table: исходная таблица
    :param row_number: индекс строки, по которой делится таблица
    :return: кортеж (table1, table2)
    :raises ValueError: при некорректном row_number
    """
    rows = table["rows"]
    if not (0 <= row_number <= len(rows)):
        raise ValueError("Некорректный номер строки для split")
    t1 = {
        "headers": table["headers"],
        "rows": rows[:row_number],
        "types": table.get("types", {}).copy()
    }
    t2 = {
        "headers": table["headers"],
        "rows": rows[row_number:],
        "types": table.get("types", {}).copy()
    }
    return t1, t2


if __name__ == "__main__":
    """
    Точка входа при запуске модуля как скрипта.

    Здесь загружается исходная таблица из CSV-файла и выводится в консоль.
    Закомментированные блоки ниже — примеры использования функций модуля.
    """
    # Загружаем исходную таблицу из Excel (CSV)
    table = load_table_csv(
        r"C:\Users\251603\PycharmProjects\pythonProject\data.csv",
        auto_types=True,
        delimiter=";"
    )

    # print("Типы столбцов:", get_column_types(table))
    print_table(table)

    # save_table_csv(table, "part.csv", max_rows=4, delimiter=";")
    #
    #     # combined = load_table_csv(
    #     #     "part_part1.csv",
    #     #     "part_part2.csv",
    #     #     auto_types=True,
    #     #     delimiter=";"
    #     # )
    #
    #     # print("\nТаблица, загруженная из двух файлов:")
    #     # print_table(combined)
    #
    #
    # # Пример проверки get_rows_by_number
    # # Ожидаем: вернётся таблица только с первой строкой
    # # test = get_rows_by_number(table, 0)
    # # print("get_rows_by_number(0):")
    # # print_table(test)
    #
    # # --- Пример проверки get_values ---
    # # Ожидаем: список фамилий
    # # print(get_values(table, "Фамилия"))
    #
    # # Поиск по имени
    # # test = get_rows_by_index(table, "Артем")
    # # print_table(test)
    #
    # # Пример проверки set_values
    # # Меняем все группы на "Тест-1"
    # # print()
    # # new_groups = ["Тест-1"] * len(table["rows"])
    # # set_values(table, new_groups, "Группа")
    # # print("После set_values для 'Группа':")
    # # print_table(table)
    #
    # # Проверка split и concat
    # # t1, t2 = split(table, 4)
    # # print("\nПосле split:")
    # # print_table(t1)
    # # print("---")
    # # print_table(t2)
    #
    # # merged = concat(t1, t2)
    # # print("\nПосле concat (должно совпадать с исходной):")
    # # print_table(merged)
    #
    # # Проверка сохранения
    # # save_table_csv(table, "out.csv", max_rows=7)
    # # print("\nТаблица сохранена в несколько файлов")