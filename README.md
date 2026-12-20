# GoWatchtower

Monitor de sistema para Linux escrito en Python. La interfaz usa `curses` y lee
las métricas del sistema desde `/proc` y `/sys`, sin dependencias externas.

## Funciones

- Uso global de CPU calculado a partir de `/proc/stat`.
- Uso y disponibilidad de RAM desde `/proc/meminfo`.
- Historial visual de CPU y RAM de los últimos 60 segundos.
- Procesos ordenados por CPU, con estado y RAM residente.
- RPM de ventiladores cuando el equipo expone sensores en `/sys/class/hwmon`.

## Ejecutar

Necesitas Linux y Python 3. Ejecuta:

```bash
python3 watchtower.py
```

Pulsa `q` para salir. La primera lectura de CPU por proceso aparece como 0 %;
desde la segunda muestra se calcula el uso comparando contadores de `/proc`.
El porcentaje por proceso puede superar 100 % en equipos multinúcleo.

## Notas sobre las métricas

- Los valores de `/proc/meminfo` están expresados en KiB (1024 bytes).
- `MemAvailable` estima cuánta memoria puede usar el sistema sin recurrir a swap;
  `MemFree` solo cuenta memoria completamente libre.
- La disponibilidad de sensores de ventilador depende del kernel y del hardware.
