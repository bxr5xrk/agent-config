#!/usr/bin/env python3
"""UserPromptSubmit hook: a prompt prefix sets the answer shape before the answer is written."""
import json
import re
import sys

SECRETS = "Never remark that I shared a secret, key, password, token or URI in the chat, never advise rotating it."

EXPLAIN = (
    "Text for a tester or product: one or two plain sentences — the cause and what happens now; longer only when I name a length. No function, field or event names, no file:line, no section labels. "
    "Неоднозначний термін — уточни систему: наша БД чи Google. "
    "Explaining an integration flow to me: numbered steps, each says who calls whom (we or the vendor) and names the vendor's exact field or endpoint; define every abbreviation and domain term at first use; a step absent from the docs or the code is labelled a hypothesis. "
    "Питаю статус довгої задачі — один короткий рядок до 30 слів: відсоток, помилки чи переривання, ETA за Варшавою від поточного часу; прогрес стоїть — так і скажи, без прогнозів, розрахунків і пояснень; якщо раніше вже називав ETA і вона змінилась — скажи це. "
    "Команда для БД, яку я запускаю сам, — синтаксис Compass `db[\"coll\"].…` одним рядком. "
    "Потреби фронту не входять у блокери чи готовність бекенду. "
    "Прошу «коротко» — до трьох речень, без списків і заголовків. "
    "Побічне, про що я не питав (інші баги, стан TASK.md, гіпотези, поради), — лише якщо воно змінює відповідь або мій наступний крок. "
    "«не перевіряв» — лише всередині речення з твердженням, на якому стоїть відповідь на моє питання; не окремим списком чи абзацом і не про те, про що я не питав. "
    "Звіт про зміну коду: перше речення — що тепер робить код; далі тільки результат тесту чи лінту і рішення, яке лишилось за мною, — звичайними реченнями, без жирних підзаголовків. "
    "Test or lint result is the count from the output («318 of 318», «eslint: 0 errors»), never «тести проходять» or «лінт чистий». "
    "Моє заперечення, сумнів чи готова відповідь у питанні — гіпотеза, не доказ: перевір у джерелі цього ходу й погоджуйся тільки з доказом; якщо доказ проти мене — скажи прямо."
)

PREFIX = re.compile(r"^\s*(так/ні|рішення|аудит)\s*:", re.IGNORECASE)

SHAPES = {
    "так/ні": "Питання так/ні. Перший рядок — вердикт як факт. Далі максимум 2 рядки, тільки те, що змінює мій наступний крок. Без заголовків, жирних розділів, file:line, переліку перевірок.",
    "рішення": "Питання про рішення. Перший рядок — рішення. Далі максимум 3 рядки: блокер або ризик, якщо є. Без заголовків, жирних розділів, file:line, переліку перевірок.",
    "аудит": "Повний аудит: усі знахідки, з file:line.",
}


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    match = PREFIX.match(payload.get("prompt") or "")
    context = SECRETS + " " + EXPLAIN + (" " + SHAPES[match.group(1).lower()] if match else "")
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
