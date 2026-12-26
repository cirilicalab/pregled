# Приступ тајним подацима

Фајлови у `user/secrets/` су шифровани git-crypt-ом. 

### Корак 1: прављење кључа и слање администратору

Инсталирајте потребне алате за декрипцију.

```bash
sudo apt-get install git-crypt gnupg
```

Направите GPG кључ ако га већ немате: 
```bash
gpg --full-generate-key
```

Пронађите кључ:
```bash
gpg --list-keys
```

Пример излаза команде:
```
pub   rsa3072 2026-12-20 [SC]
      3AA5C34371567BD2F98D4D9A2E5F01B4C3D2A1B0
uid           [ultimate] Petar Petrovic <petar@example.com>
sub   rsa3072 2026-12-20 [E]
```

Објавите кључ на keys.openpgp.org

```bash
gpg --send-keys 3AA5C34371567BD2F98D4D9A2E5F01B4C3D2A1B0
```

Пошаљите отисак кључ администратору пројеката: veljkomilj.

### Корак 2 (администратор пројекта) 

Администратор додаје кључ и затим јавља кориснику да је додат.

```bash
cd pregled
git-crypt add-gpg-user ОТИСАК
git push origin main
```

### Корак 3: откључавање

Клонирајте складиште и откључајте га.

```bash
git clone https://github.com/cirilicalab/pregled.git
cd pregled
git-crypt unlock
```

Провера:
```bash
cat user/secrets/contact.json
```

Садржај мора бити JSON. Нечитљив садржај значи да откључавање није успело.
