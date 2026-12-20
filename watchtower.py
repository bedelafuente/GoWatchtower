import curses
import os
import time
from collections import deque
from pathlib import Path

# with se usa para verificar que los recursos sean
# liberados después de su uso, se usa para manejar recursos


def leer_ram_info():
    claves = {
        "MemTotal:": "memoriaTotal",
        "MemFree:": "memoriaLibre",
        "MemAvailable:": "memoriaDisponible",
    }
    memorias = {
        "memoriaTotal": 0.0,
        "memoriaLibre": 0.0,
        "memoriaDisponible": 0.0,
    }

    with open("/proc/meminfo", mode="r") as f:
        for linea in f:
            partes = linea.split()
            if not partes:
                continue

            clave_proc = partes[0]
            if clave_proc in claves:
                valor_gib = round(int(partes[1]) / (1024 * 1024), 3)
                memorias[claves[clave_proc]] = valor_gib

    usada = round(memorias["memoriaTotal"] - memorias["memoriaDisponible"], 3)
    memorias["memoriaUsada"] = usada
    if memorias["memoriaTotal"] > 0:
        memorias["porcentajeUso"] = round(
            (usada / memorias["memoriaTotal"]) * 100, 1
        )
    else:
        memorias["porcentajeUso"] = 0.0

    return memorias


def leer_ventiladores():
    hwmon_base = Path("/sys/class/hwmon")
    ventiladores = []

    if not hwmon_base.exists():
        return ventiladores

    for dispositivo in sorted(hwmon_base.glob("hwmon*")):
        archivo_nombre = dispositivo / "name"
        if archivo_nombre.exists():
            nombre_sensor = archivo_nombre.read_text().strip()
        else:
            nombre_sensor = dispositivo.name

        for archivo_fan in sorted(dispositivo.glob("fan*_input")):
            try:
                rpm = int(archivo_fan.read_text().strip())
                nombre_fan = archivo_fan.name.replace("_input", "")
                ventiladores.append(
                    {
                        "sensor": nombre_sensor,
                        "ventilador": nombre_fan,
                        "rpm": rpm,
                    }
                )
            except (OSError, ValueError):
                continue

    return ventiladores


def leer_cpu_ticks():
    """Lee los contadores acumulados de CPU desde /proc/stat -> (idle, total)."""
    with open("/proc/stat", mode="r") as f:
        primera_linea = f.readline().split()

    # Formato: cpu user nice system idle iowait irq softirq steal ...
    valores = [int(x) for x in primera_linea[1:]]
    idle = valores[3] + valores[4]  # idle + iowait
    total = sum(valores)
    return idle, total


def calcular_uso_cpu(anterior, actual):
    """Calcula el porcentaje de uso de CPU entre dos lecturas (deltas)."""
    idle_ant, total_ant = anterior
    idle_act, total_act = actual

    delta_total = total_act - total_ant
    delta_idle = idle_act - idle_ant

    if delta_total <= 0:
        return 0.0

    uso = ((delta_total - delta_idle) / delta_total) * 100
    return round(uso, 1)


def leer_procesos(limite=12, ticks_anteriores=None, delta_total=0):
    """Lee procesos y estima su CPU (porcentaje de un núcleo) y uso de RAM."""
    procesos = []
    ticks_actuales = {}
    ticks_anteriores = ticks_anteriores or {}

    for entrada in Path("/proc").iterdir():
        if not entrada.name.isdigit():
            continue

        pid = int(entrada.name)
        try:
            nombre = (entrada / "comm").read_text().strip()
            # comm puede contener espacios/paréntesis; los campos de stat
            # posteriores al último ')' tienen índices estables.
            stat = (entrada / "stat").read_text()
            campos = stat[stat.rfind(")") + 2:].split()
            ticks_cpu = int(campos[11]) + int(campos[12])  # utime + stime
            ticks_actuales[pid] = ticks_cpu
            cpu = 0.0
            if pid in ticks_anteriores and delta_total > 0:
                cpu = max(0.0, (ticks_cpu - ticks_anteriores[pid]) / delta_total
                          * os.cpu_count() * 100)
            estado = "?"
            ram_kib = 0

            with open(entrada / "status", mode="r") as f:
                for linea in f:
                    if linea.startswith("State:"):
                        estado = linea.split()[1]
                    elif linea.startswith("VmRSS:"):
                        ram_kib = int(linea.split()[1])
                        break

            procesos.append(
                {
                    "pid": pid,
                    "nombre": nombre,
                    "estado": estado,
                    "ram_mib": round(ram_kib / 1024, 1),
                    "cpu": round(cpu, 1),
                }
            )
        except (FileNotFoundError, PermissionError, ProcessLookupError, ValueError):
            # Es normal que un proceso termine mientras escaneamos /proc
            continue

    procesos.sort(key=lambda p: p["cpu"], reverse=True)
    return procesos[:limite], ticks_actuales


def dibujar_historial(valores, ancho):
    """Dibuja una serie como bloques verticales, escalada entre 0 y 100%."""
    bloques = " ▁▂▃▄▅▆▇█"
    valores = list(valores)[-max(1, ancho):]
    return "".join(bloques[min(8, int(max(0, min(100, v)) / 12.5))] for v in valores)


def dibujar_barra(porcentaje, ancho=28):
    llenos = int((porcentaje / 100) * ancho)
    llenos = max(0, min(ancho, llenos))
    return "[" + ("█" * llenos) + ("░" * (ancho - llenos)) + "]"


def color_porcentaje(porcentaje):
    if porcentaje >= 85:
        return curses.color_pair(3)  # Rojo
    if porcentaje >= 60:
        return curses.color_pair(2)  # Amarillo
    return curses.color_pair(1)      # Verde


def interfaz(stdscr):
    curses.curs_set(0)
    stdscr.nodelay(True)

    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_GREEN, -1)
    curses.init_pair(2, curses.COLOR_YELLOW, -1)
    curses.init_pair(3, curses.COLOR_RED, -1)
    curses.init_pair(4, curses.COLOR_CYAN, -1)

    cpu_anterior = leer_cpu_ticks()
    procesos_anteriores = {}
    historial_cpu = deque(maxlen=60)
    historial_ram = deque(maxlen=60)
    ultimo_refresco = 0.0

    while True:
        tecla = stdscr.getch()
        if tecla in (ord("q"), ord("Q")):
            break

        ahora = time.monotonic()
        if ahora - ultimo_refresco < 1.0:
            time.sleep(0.1)
            continue

        ultimo_refresco = ahora
        cpu_actual = leer_cpu_ticks()
        delta_total = cpu_actual[1] - cpu_anterior[1]
        uso_cpu = calcular_uso_cpu(cpu_anterior, cpu_actual)
        cpu_anterior = cpu_actual

        ram = leer_ram_info()
        fans = leer_ventiladores()
        procesos, procesos_anteriores = leer_procesos(
            limite=12,
            ticks_anteriores=procesos_anteriores,
            delta_total=delta_total,
        )
        historial_cpu.append(uso_cpu)
        historial_ram.append(ram["porcentajeUso"])

        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()

        try:
            stdscr.addstr(
                0, 0, " GoWatchtower (Python) — Presiona 'q' para salir ",
                curses.color_pair(4) | curses.A_BOLD,
            )

            # CPU
            barra_cpu = dibujar_barra(uso_cpu)
            stdscr.addstr(2, 0, f"CPU: {barra_cpu} {uso_cpu:5.1f}%", color_porcentaje(uso_cpu))

            # RAM
            barra_ram = dibujar_barra(ram["porcentajeUso"])
            stdscr.addstr(
                3, 0,
                f"RAM: {barra_ram} {ram['porcentajeUso']:5.1f}%  "
                f"({ram['memoriaUsada']:.2f} / {ram['memoriaTotal']:.2f} GiB | "
                f"Disp: {ram['memoriaDisponible']:.2f} GiB)",
                color_porcentaje(ram["porcentajeUso"]),
            )

            stdscr.addstr(4, 2, f"CPU 60s: {dibujar_historial(historial_cpu, max_x - 12)}")
            stdscr.addstr(5, 2, f"RAM 60s: {dibujar_historial(historial_ram, max_x - 12)}")

            # Ventiladores
            if fans:
                texto_fans = " | ".join(
                    f"{f['sensor']}/{f['ventilador']}: {f['rpm']} RPM" for f in fans
                )
            else:
                texto_fans = "Sin sensores detectados"
            # Tabla de procesos
            stdscr.addstr(7, 0, f"Ventiladores: {texto_fans[: max_x - 15]}")
            stdscr.addstr(9, 0, f"{'PID':>7}  {'EST':<3}  {'CPU %':>7}  {'RAM (MiB)':>10}  {'PROCESO'}", curses.A_BOLD)
            stdscr.addstr(10, 0, "-" * max(0, min(70, max_x - 1)))

            for idx, proc in enumerate(procesos):
                fila = 11 + idx
                if fila >= max_y - 1:
                    break
                linea = f"{proc['pid']:>7}  {proc['estado']:<3}  {proc['cpu']:>7.1f}  {proc['ram_mib']:>10.1f}  {proc['nombre']}"
                stdscr.addstr(fila, 0, linea[: max_x - 1])
        except curses.error:
            pass

        stdscr.refresh()


if __name__ == "__main__":
    curses.wrapper(interfaz)
