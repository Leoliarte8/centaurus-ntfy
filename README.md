# Centaurus CCU → ntfy

Monitor de solo lectura para Star Citizen. Arranca con los dos CCU ya adquiridos (C1→Marauder, RAFT→Hyūn), 22,51 € pagados y objetivo de 120 € IVA incluido. No conecta a tu hangar ni realiza compras, canjes o upgrades. La nave inicial se presupone Avenger Titan Renegade ($75); corrígela en `config.json` si hace falta.

## Instalación gratuita

1. Crea un repositorio nuevo en GitHub: https://github.com/new . Para ejecución gratuita sin cuota de minutos elige **Public**. El código/configuración/estado serán visibles; el secreto de ntfy no. Si prefieres privacidad, elige Private y controla la cuota y el límite de gastos de Actions.
2. Descomprime este ZIP. Desde la carpeta `centaurus-ntfy` usa Git (o GitHub Desktop) para subir **todos** los archivos, también la carpeta oculta `.github`. Ejemplo con GitHub CLI en tu ordenador (no pegues credenciales en el chat):

   ```sh
   gh auth login
   git init -b main
   git add .
   git commit -m "Monitor Centaurus ntfy"
   gh repo create centaurus-ntfy --public --source=. --remote=origin --push
   ```

   Si ya creaste el repositorio en la web, no repitas `gh repo create`; añade su URL como `origin` y ejecuta `git push -u origin main`.
3. Instala ntfy en el móvil (https://ntfy.sh/). Genera un nombre de topic aleatorio, por ejemplo ejecuta `python -c "import secrets; print('ccu-'+secrets.token_hex(20))"`. Suscríbete a ese topic en la app; el servidor es `https://ntfy.sh`. **Los topics gratuitos sin protección son públicos para quien conozca su nombre**. No compartas el tuyo, no lo guardes en el repositorio ni lo uses para datos sensibles.
4. En GitHub entra a Settings → Secrets and variables → Actions → New repository secret. Nombre: `NTFY_TOPIC`; valor: el topic generado. Opcional: `NTFY_TOKEN` si usas autenticación en ntfy. Nunca escribas estos datos en los archivos.
5. En Actions → Centaurus CCU - ntfy → Run workflow, selecciona `test`: debes recibir una notificación en el móvil. Después ejecuta `dry-run` y revisa el log para confirmar que lee los catálogos reales. Finalmente `check` para activar una comprobación ordinaria. La programación ejecuta una comprobación cada hora, minuto 17 UTC, incluso con el ordenador apagado.
6. Si el guardado de `state.json` falla porque el repositorio impide escrituras de GitHub Actions, verifica Settings → Actions → General → Workflow permissions, o ajusta la protección de la rama para este bot. No amplíes permisos de otros repositorios. El workflow solicita únicamente `contents: write` para guardar el estado.

GitHub Actions estándar es gratis en repositorios públicos (https://docs.github.com/en/actions/concepts/billing-and-usage). GitHub puede retrasar o saltar ejecuciones programadas y deshabilitar horarios si no hay actividad durante 60 días (https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Comprueba de vez en cuando que sigue activo. ntfy.sh gratuito tiene límites de uso; un monitor de novedades no debería alcanzarlos.

## Qué hace

- Lee el catálogo y las ofertas CCU de CCU Ladder, con las listas de Citadel y Star Notifier como fuentes adicionales; separa explícitamente las ofertas standalone.
- Optimiza los tres huecos antes/entre/después de los dos CCU comprados mediante un grafo de valores ascendentes. Los CCU comprados son obligatorios.
- Avisa por ntfy si una oferta útil no se había visto, mejora el coste calculado, cambia un valor de los extremos de la cadena o entra en 120 € / alternativa 135 €. La alternativa no es un presupuesto aprobado. Guarda el estado en el repo para evitar mensajes repetidos.
- Da origen/destino, coste/ahorro, estimación con IVA español, total acumulado y enlace a RSI. El cambio inicial se basa en el carrito de 22,51 € por $20 antes de IVA; puedes actualizar `eur_per_usd_with_vat` en `config.json` cuando RSI cambie su conversión.

## Limitaciones importantes

No es una API oficial en tiempo real de RSI; las webs comunitarias actualizan con distinta frecuencia y pueden retrasar, omitir o cambiar precios/HTML. Los modelos de grafos usan valores y disponibilidad de destino del catálogo, pero no pueden confirmar las restricciones específicas de cada pareja origen/destino en el checkout real. Por eso las alertas son candidatas, requieren comprobar la edición Warbond y el precio final en la [tienda oficial](https://robertsspaceindustries.com/en/pledge/ship-upgrades). No se alerta de una fecha de caducidad inexistente. Si no se puede leer el catálogo el script falla sin sobreescribir el estado; revisa GitHub Actions si hay fallos. Si una fuente no funciona pero las demás sí, el script continúa. No se garantiza el objetivo de coste ni un plazo de espera. No utiliza datos históricos como si fueran ofertas actuales.

## Desarrollo

`python3 -m unittest -v` ejecuta las pruebas locales sin internet. `python3 monitor.py --dry-run` consulta catálogos sin enviar ntfy ni escribir estado. `python3 monitor.py --test-notification` prueba ntfy con las variables de entorno. Solo biblioteca estándar de Python 3. No se ha comprobado aún el acceso real desde un runner de GitHub ni la recepción en un teléfono; realiza las pruebas anteriores antes de depender de las alertas.
