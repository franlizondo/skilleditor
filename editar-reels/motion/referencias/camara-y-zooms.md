# Cámara y zooms suaves (cabeza parlante)

Lo aplica `scripts/montar.py` sobre la toma (con OpenCV, fotograma a fotograma, sin saltos de píxel). Los subtítulos y gráficos
de delante NO se mueven con el zoom; el texto de detrás de la cabeza sí (va pegado a la escena).

## Las reglas
1. **La cámara nunca se para**: zoom lento y continuo de 1,00 a 1,04 durante todo el reel (`camara.base`), en línea recta.
2. **Gancho**: el primer segundo entra un 5 % más cerca y se asienta en 0,9 s (`camara.gancho`, 1.0 lo apaga).
3. **Golpes suaves en las palabras clave** (`camara.golpes`): suben 6-8 % en ~0,55 s con curva lento-rápido-lento (la «Easy Ease»
   fuerte de After Effects), se quedan mientras dura la idea (~1,4 s) y bajan en ~0,7 s. Uno cada 4 s como mucho, alternando
   8 % y 6 %. Empiezan 0,25 s antes de la palabra para que el pico caiga en ella.
4. **Máximo 12 %** en total (`camara.max`). Más se nota, se pierde nitidez y la cabeza roza el borde.
5. **Anclado en la cara**: el centro del zoom es la cara de cada momento (detectada cada 0,25 s y suavizada ~1 s). Así la cara
   nunca sale de cuadro y, con varias tomas de encuadre distinto, cada tramo usa su propia ancla. Si el zoom fuera a cortar la
   cabeza por arriba, se reduce solo en ese momento.
6. **Nada de saltos**: ningún punch-in seco, ningún rebote de escala, ningún parpadeo en los cortes.

## Ejemplos para `trabajo/plan.json`
```json
"camara": {"base": [1.0, 1.04], "golpes": "auto", "max": 1.12}
"camara": {"base": [1.0, 1.03], "golpes": [{"palabra": "gratis", "escala": 1.08}, {"palabra": "Claude", "n": 2, "escala": 1.06, "dura": 2.0}]}
"camara": {"base": [1.02, 1.0], "golpes": [], "gancho": 1.0}          ← muy tranquilo: un zoom out lentísimo y nada más
```

## Comprobarlo
- `montar.py --vistazo` pone el zoom de cada momento en la hoja («zoom 1.08») y la cara en rojo.
- La puerta final mira cada 0,1 s que ningún gráfico tapa la cara con el zoom de ese momento (`trabajo/montaje.json → cara`).
- Para ver un golpe de cerca: `python "{SKILL}/scripts/hoja.py" --video trabajo/reel-video.mp4 --salida trabajo/hojas/golpe.jpg --desde 12.0 --hasta 14.0 --cada 0.1`.
