---
name: "inbox-por-ubicacion"
description: "Lista los aplicantes en Inbox de una vacante de Teamtailor agrupados por lo que respondieron en 'Where are you based?': EE.UU., LATAM, Brasil y resto del mundo."
---

# Inbox por ubicación

Toma una vacante de Teamtailor, junta a todos los aplicantes que están en el stage **Inbox** y los separa según lo que contestaron en la pregunta de aplicación **"Where are you based? (City & Country)"** (pregunta canónica, id **75227**).

## Qué necesito de la usuaria
- El link de la vacante en Teamtailor (`.../jobs/<JOB_ID>/...`) o el nombre del rol + cliente.
- Si no lo pasó, pedirlo en una sola línea antes de arrancar. No adivinar la vacante.

## Cómo hacerlo
1. **Conexión**: usar el cliente de la skill `atomic-recruiting:teamtailor-connect` (`scripts/tt_client.py`, funciones `get_pages` y `get_one`). Leer su `references/teamtailor-api.md` si hace falta (ojo: `page[size]` máximo 30, rate limit ~48 req/10s).
2. **Encontrar el JOB_ID**: del link, o con `get_pages("jobs", {})` buscando por título.
3. **Aplicantes en Inbox**:
   ```python
   apps, inc = get_pages("job-applications", {"filter[job]": JOB_ID, "include": "candidate,stage"})
   ```
   Quedarse con las aplicaciones cuyo stage se llama "Inbox" (o cuyo `stage-type` es `inbox`). Si no aparece ningún stage con ese nombre, listar los stages de la vacante y preguntarle cuál es el de entrada.
4. **Respuesta a la pregunta de ubicación**, por cada candidato:
   ```python
   r = get_one(f"candidates/{cid}/answers", {"include": "question"})
   ```
   Tomar la respuesta cuya pregunta tenga id 75227 o cuyo título contenga "Where are you based". Usar el texto tal cual lo escribió el candidato.
   - Si ese endpoint no devuelve nada, probar `get_pages("answers", {"filter[candidate]": cid, "include": "question"})`.
   - Si el candidato no respondió, ponerlo en un grupo aparte "No respondió" (se puede mostrar al lado, entre paréntesis, la ciudad/país de `locations` como referencia, aclarando que no es su respuesta).
5. **Clasificar** según el país que surge de la respuesta (no del teléfono):
   - **EE.UU.**: Estados Unidos (incluye Puerto Rico; marcarlo si aparece).
   - **Brasil**: siempre aparte de LATAM.
   - **LATAM**: México, Centroamérica, Caribe hispano y el resto de Sudamérica (Argentina, Chile, Uruguay, Paraguay, Bolivia, Perú, Ecuador, Colombia, Venezuela, Guatemala, Honduras, El Salvador, Nicaragua, Costa Rica, Panamá, Cuba, República Dominicana).
   - **Fuera de LATAM y EE.UU.**: todo lo demás (Canadá, España, Europa, Asia, África, etc.).
   - **Dudosos**: si la respuesta es ambigua (solo una ciudad que existe en varios países, "remote", "worldwide", dos países), ponerlo en "Para revisar" con la respuesta textual. No inventar el país.

## Formato de salida
En el chat, en español, sin intro larga. Cuatro listas (más "Para revisar" y "No respondió" solo si hay alguien):

**EE.UU. (n)**
- Nombre Apellido: respuesta tal cual

**LATAM (n)**
- ...

**Brasil (n)**
- ...

**Fuera de LATAM y EE.UU. (n)**
- ...

Al final, una línea con el total de aplicantes en Inbox. Si la usuaria lo pide, sumar el `profile-url` de cada uno (nunca links de CV, que vencen).

## Reglas
- Solo lectura: no mover candidatos de stage, no etiquetar, no escribir nada en Teamtailor.
- Reportar fielmente: si una llamada devuelve 0 o error, decirlo y mostrar qué se consultó.
- No comparar ni evaluar candidatos, solo listar.