---
template: scoring_card
---

::: crumbs
[← Главни приказ](../index.html){sep}{store_name_here}
:::

::: section.card
::: detail-head
::: detail-heading
::: detail-eyebrow
Процена нивоа подршке за ћирилицу
:::
# {store_name} {category_badge} {.detail-title}
::: detail-url
[{store_url}]({store_url_href})
:::
::: /detail-heading
{score_block}
::: /detail-head

[Табела критеријума](#criteria-table)

[Напомена за 100+](#bonus-note)

[Формула](#score-formula)
:::

## Колоне табеле

- crit: Критеријум
- result: Резултат
- penalty: Одбијени поени
- shot: Снимак екрана

## Називи критеријума

- ui: Ћирилични интерфејс
- default: Подразумевана ћирилица
- name: Име и презиме
- address: Адреса
- city: Град и држава
- total: Укупни одбитак

## Називи пилула

- yes: ● Да
- partial: ◐ Делимично
- no: ◯ Не

## Остали називи

- evidence: Снимак екрана ↗
- empty: —

## Напомена за 100+

::: bonus-note
**Зашто 100+?** Сајт има савршен резултат (100) и подразумевано се отвара на српској ћирилици те добија ознаку 100+.
:::

## Формула

Оцена = 100 - {deductions} = {score}
