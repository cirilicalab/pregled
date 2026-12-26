# Како направити тест податке

Ово гит складиште већ садржи информације за тест корисника и ова процедура је неопходна само у случају да желите да га промените.


## Информације о кориснику

Прво копирате празне шаблоне за ово:
```bash
cp user/secrets-examples/contact.example.json user/secrets/contact.json
cp user/secrets-examples/email.example.json user/secrets/email.json
```

Затим попуните `contact.json` и `email.json`.

## Налози на радњама
Копирате празне шаблоне:

```bash
cp user/secrets-examples/accounts.example.json user/secrets/accounts.json
```

Затим попуните `accounts.json` — по један налог по радњи, кључ је домен радње.

## Гугл Аналитикс
Уколико мењате гугл аналитикс.

```bash
cp user/secrets-examples/analytics.example.json user/secrets/analytics.json
```

Затим попуните `ga_measurement_id` у `analytics.json` (формат `G-XXXXXXXXXX`).
