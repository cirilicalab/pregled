# Поља која пратимо аутоматизацијом

Свака скрипта (`src/<продавница>.py`, заједничка библиотека `src/pregled.py`) прати гост
ток наруџбе са тест подацима из `user/contact.json`, без слања наруџбе, и бележи резултат
у `out/<продавница>/scorecard.json`.

| Поље | Могуће вредности | Опис |
|---|---|---|
| `site` (`name`, `category`, `url`) | `category`: `"shopping"` (куповина) | Основни подаци о продавници. |
| `generated_at` | `YYYY-MM-DD HH:MM:SS±hh:mm` | Датум и време скенирања. |
| `site_script` | `latin`, `both`, `cyrillic` | Писмо видљивог текста на почетној страни (свежа сесија): `latin` < 5% ћириличних слова, `both` 5–80%, `cyrillic` > 80% (`CYRILLIC_UI_THRESHOLD`). |
| `cyrillic_ui_default` | `yes`, `no` | Да ли се сајт подразумевано отвара на ћирилици (> 80% ћириличних слова у свежој сесији). |
| `cyrillic_ui_available` | `yes`, `no` | Да ли постоји видљив преклопник за српску ћирилицу (избор језика/писма). |
| `cyrillic_ui_note` | слободан текст | Кратак опис налаза са бројем слова и евентуалним преклопником. |
| `allows_cyrillic_input` | `yes`, `partial`, `no` | Изведено из `cyrillic_input_detail`: `yes` = сва три поља `yes`, `no` = сва три `no`, `partial` = мешовито. |
| `cyrillic_input_detail.name` | `yes`, `partial`, `no` | Унос имена и презимена на ћирилици. |
| `cyrillic_input_detail.address` | `yes`, `partial`, `no` | Унос адресе на ћирилици. |
| `cyrillic_input_detail.city name` | `yes`, `partial`, `no` | Унос назива града на ћирилици. |
| `evidence` | мапа `назив → screenshots/*.png` | Снимци са заглављем (URL, датум/време, назив): `site_script`, `cyrillic_ui_option` (ако постоји преклопник), `cyrillic_name`, `cyrillic_address`, `cyrillic_city`, `checkout_ready`, `payment_step` (опционо). |
| `notes` | листа текстова | Напомене о току, латиничној контроли и заустављању пре слања наруџбе. |

Напомене:
- Аутоматизације за `cyrillic_input_detail` тренутно уписују само `yes` или `no`; вредност
  `partial` је предвиђена шемом.
- Поље је `yes` ако прво прође латинична контрола, а затим ћирилична вредност остане након
  напуштања поља (blur) / избора предлога без грешке валидације, односно ако претрага на
  ћирилици пронађе и дозволи избор предлога (чак и ако се након избора прикаже латиница).
- `cyrillic_ui_verdict()` (`src/pregled.py`, `src/build_www.py`) изводи:
  `default` (`cyrillic_ui_default == yes`), `optional` (само `cyrillic_ui_available == yes`)
  или `none`.

## Рачунање оцене
Оцена подршке ћирилици се креће од 0 до 100. Такође уз 100 је могуће зарадити и додатни +, дакле 100+.

Оцену рачунамо тако што кренемо од 100 поена и онда одбијамо одређен број поена за сваки недостатак сајта:
- cyrillic_ui_available == no : -40
- cyrillic_input_detail.name : no (-20), partial (-10)
- cyrillic_input_detail.address : no (-20), partial (-10)
- cyrillic_input_detail.city_name : no (-20), partial (-10)
Уколико сајт има савршену оцену онда му се може доделити 100+ ако је cyrillic_ui_default == yes

Сајт који има cyrillic_ui_available == yes у табели има означено да му је интерфејс на ћирилици.
