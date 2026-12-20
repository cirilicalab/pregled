"""Interactive demos and copy-paste snippets for common-errors pages."""

import html
import json

from site_common import RES_DIR, esc


GRADOVI_PATH = RES_DIR / "gradovi-srbija.json"
DRZAVE_PATH = RES_DIR / "drzave.json"
ULICE_PATH = RES_DIR / "ulice-srbija.json"

DRZAVA_LISTA_CORE_JS = r"""
  var COUNTRIES = __COUNTRIES_JSON__;
  var currentScript = "cyr";

  function countryLabel(c) {
    return currentScript === "cyr" ? c.naziv : c.name;
  }

  function populateSelect(select, placeholder) {
    var selected = select.value || "RS";
    select.innerHTML = "";
    if (placeholder) {
      var ph = document.createElement("option");
      ph.value = "";
      ph.textContent = placeholder;
      select.appendChild(ph);
    }
    var groups = [
      [currentScript === "cyr" ? "Регион" : "Region", COUNTRIES.filter(function (c) { return c.region; })],
      [currentScript === "cyr" ? "Остале државе" : "Other countries",
       COUNTRIES.filter(function (c) { return !c.region; }).sort(function (a, b) {
         return a.naziv.localeCompare(b.naziv, "sr");
       })]
    ];
    groups.forEach(function (g) {
      var og = document.createElement("optgroup");
      og.label = g[0];
      g[1].forEach(function (c) {
        var opt = document.createElement("option");
        opt.value = c.code;
        opt.textContent = countryLabel(c);
        og.appendChild(opt);
      });
      select.appendChild(og);
    });
    select.value = selected;
  }

  function bindScriptToggle(toggleEl, onChange) {
    toggleEl.querySelectorAll("button[data-script]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        currentScript = btn.getAttribute("data-script");
        toggleEl.querySelectorAll("button[data-script]").forEach(function (b) {
          var isActive = b === btn;
          b.classList.toggle("active", isActive);
          b.setAttribute("aria-pressed", isActive ? "true" : "false");
        });
        onChange(currentScript);
      });
    });
  }
"""

DRZAVA_LISTA_SNIPPET_TEMPLATE = r"""<!-- Падајућа листа за државу са ћирилицом, латиницом и ISO кодовима -->
<div class="country-field">
  <div class="country-label-row">
    <label for="country">Држава</label>
    <div class="script-toggle" id="script-toggle" role="group" aria-label="Избор писма">
      <button type="button" data-script="cyr" class="active" aria-pressed="true">Ћир</button>
      <button type="button" data-script="lat" aria-pressed="false">Lat</button>
    </div>
  </div>
  <select id="country" name="country"></select>
  <input id="country_latin" name="country_latin" type="hidden">
</div>

<style>
.country-field { margin-bottom: 12px; max-width: 340px; }
.country-label-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
.country-label-row label { font-weight: 600; }
.country-field select { width: 100%; padding: 8px 10px; box-sizing: border-box; }
.script-toggle { display: inline-flex; gap: 2px; padding: 2px; border: 1px solid #ccc; border-radius: 999px; }
.script-toggle button { border: none; background: transparent; padding: 2px 10px; border-radius: 999px; cursor: pointer; font-size: 13px; }
.script-toggle button.active { background: #5b4fd8; color: #fff; }
</style>

<script>
(function () {
__CORE_JS__

  var select = document.getElementById("country");
  var latInput = document.getElementById("country_latin");

  function syncLatin() {
    var c = COUNTRIES.find(function (item) { return item.code === select.value; });
    latInput.value = c ? c.name : "";
  }

  populateSelect(select, "— Изаберите државу —");
  syncLatin();

  select.addEventListener("change", syncLatin);
  bindScriptToggle(document.getElementById("script-toggle"), function (script) {
    populateSelect(select, script === "cyr" ? "— Изаберите државу —" : "— Select country —");
    syncLatin();
  });
})();
</script>"""

NAME_PATTERN_RANGES = (
    r"^[A-Za-zČĆŽŠĐčćžšđА-Яа-яЂђЈјЉљЊњЋћЏџ]+"
    r"(?:[ '\-]+[A-Za-zČĆŽŠĐčćžšđА-Яа-яЂђЈјЉљЊњЋћЏџ]+)*$"
)
NAME_PATTERN_UNICODE = r"^[\p{L}\p{M}]+(?:[ '\-]+[\p{L}\p{M}]+)*$"

IME_PREZIME_SNIPPET_TEMPLATE = r"""<!-- Провера имена и презимена на ћирилици и латиници -->
<form id="name-form">
  <div class="name-field">
    <label for="first_name">Име</label>
    <input id="first_name" name="first_name" type="text" required autocomplete="given-name"
           pattern="__NAME_PATTERN__"
           title="Само слова (ћирилица или латиница), размак, цртица и апостроф">
    <div class="name-error" id="first_name_error"></div>
  </div>
  <div class="name-field">
    <label for="last_name">Презиме</label>
    <input id="last_name" name="last_name" type="text" required autocomplete="family-name"
           pattern="__NAME_PATTERN__"
           title="Само слова (ћирилица или латиница), размак, цртица и апостроф">
    <div class="name-error" id="last_name_error"></div>
  </div>
  <button type="submit">Настави</button>
</form>

<style>
.name-field { margin-bottom: 10px; max-width: 340px; }
.name-field label { display: block; font-weight: 600; margin-bottom: 4px; }
.name-field input { width: 100%; padding: 8px 10px; box-sizing: border-box; }
.name-field input.invalid { border-color: #c62828; }
.name-error { color: #c62828; font-size: 13px; margin-top: 4px; min-height: 1.4em; }
</style>

<script>
(function () {
  var form = document.getElementById("name-form");
  form.noValidate = true;
  var submitBtn = form.querySelector('button[type="submit"]');
  var fields = [
    { input: document.getElementById("first_name"), label: "Име" },
    { input: document.getElementById("last_name"), label: "Презиме" }
  ];

  function checkField(field, trimValue) {
    if (trimValue) field.input.value = field.input.value.trim();
    var ok = field.input.checkValidity();
    field.input.classList.toggle("invalid", !ok);
    document.getElementById(field.input.id + "_error").textContent = ok ? "" :
      "Само слова, размак, цртица и апостроф";
    return ok;
  }

  fields.forEach(function (field) {
    field.input.addEventListener("blur", function (e) {
      if (e.relatedTarget === submitBtn) return;
      checkField(field, true);
    });
    field.input.addEventListener("input", function () {
      if (field.input.classList.contains("invalid")) checkField(field, false);
    });
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var ok = fields.map(function (field) { return checkField(field, true); }).every(Boolean);
    if (ok) {
      // Подаци су исправни — наставите са слањем форме
    } else {
      var firstBad = fields.filter(function (f) {
        return f.input.classList.contains("invalid");
      })[0];
      if (firstBad) firstBad.input.focus();
    }
  });
})();
</script>"""

ADDRESS_PATTERN_RANGES = (
    r"^(?=.*[A-Za-zČĆŽŠĐčćžšđА-Яа-яЂђЈјЉљЊњЋћЏџ])"
    r"[A-Za-zČĆŽŠĐčćžšđА-Яа-яЂђЈјЉљЊњЋћЏџ0-9 .,\-\/'\(\)]+$"
)
ADDRESS_PATTERN_UNICODE = r"^(?=.*[\p{L}\p{M}])[\p{L}\p{M}0-9 .,\-\/'\(\)]+$"

ULICA_PROVERA_SNIPPET_TEMPLATE = r"""<!-- Провера адресе (улица и број) на ћирилици и латиници -->
<form id="address-form">
  <div class="address-field">
    <label for="address">Улица и број</label>
    <input id="address" name="address" type="text" required autocomplete="street-address"
           placeholder="нпр. Јурија Гагарина 1"
           pattern="__ADDRESS_PATTERN__"
           title="Унесите улицу и број (барем једно слово)">
    <div class="address-error" id="address_error"></div>
  </div>
  <button type="submit">Настави</button>
</form>

<style>
.address-field { margin-bottom: 10px; max-width: 420px; }
.address-field label { display: block; font-weight: 600; margin-bottom: 4px; }
.address-field input { width: 100%; padding: 8px 10px; box-sizing: border-box; }
.address-field input.invalid { border-color: #c62828; }
.address-error { color: #c62828; font-size: 13px; margin-top: 4px; min-height: 1.4em; }
</style>

<script>
(function () {
  var form = document.getElementById("address-form");
  form.noValidate = true;
  var input = document.getElementById("address");
  var errorEl = document.getElementById("address_error");
  var submitBtn = form.querySelector('button[type="submit"]');
  var letterRe = /[A-Za-zČĆŽŠĐčćžšđА-Яа-яЂђЈјЉљЊњЋћЏџ]/;

  function checkField(trimValue) {
    if (trimValue) input.value = input.value.trim();
    var ok = input.checkValidity();
    input.classList.toggle("invalid", !ok);
    var text = "";
    if (!ok) {
      if (input.validity.valueMissing) {
        text = "Поље је обавезно";
      } else if (!letterRe.test(input.value)) {
        text = "Унесите улицу (барем једно слово)";
      } else {
        text = "Недозвољен знак у адреси";
      }
    }
    errorEl.textContent = text;
    return ok;
  }

  input.addEventListener("blur", function (e) {
    if (e.relatedTarget === submitBtn) return;
    checkField(true);
  });
  input.addEventListener("input", function () {
    if (input.classList.contains("invalid")) checkField(false);
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (checkField(true)) {
      // Адреса је исправна — наставите са слањем форме
    } else {
      input.focus();
    }
  });
})();
</script>"""

GRAD_PROVERA_SNIPPET_TEMPLATE = r"""<!-- Провера назива града на ћирилици и латиници -->
<form id="city-form">
  <div class="city-field">
    <label for="city">Град</label>
    <input id="city" name="city" type="text" required autocomplete="address-level2"
           placeholder="нпр. Београд"
           pattern="__NAME_PATTERN__"
           title="Само слова (ћирилица или латиница), размак, цртица и апостроф">
    <div class="city-error" id="city_error"></div>
  </div>
  <button type="submit">Настави</button>
</form>

<style>
.city-field { margin-bottom: 10px; max-width: 340px; }
.city-field label { display: block; font-weight: 600; margin-bottom: 4px; }
.city-field input { width: 100%; padding: 8px 10px; box-sizing: border-box; }
.city-field input.invalid { border-color: #c62828; }
.city-error { color: #c62828; font-size: 13px; margin-top: 4px; min-height: 1.4em; }
</style>

<script>
(function () {
  var form = document.getElementById("city-form");
  form.noValidate = true;
  var input = document.getElementById("city");
  var errorEl = document.getElementById("city_error");
  var submitBtn = form.querySelector('button[type="submit"]');

  function checkField(trimValue) {
    if (trimValue) input.value = input.value.trim();
    var ok = input.checkValidity();
    input.classList.toggle("invalid", !ok);
    errorEl.textContent = ok ? "" :
      (input.validity.valueMissing
        ? "Поље је обавезно"
        : "Само слова, размак, цртица и апостроф");
    return ok;
  }

  input.addEventListener("blur", function (e) {
    if (e.relatedTarget === submitBtn) return;
    checkField(true);
  });
  input.addEventListener("input", function () {
    if (input.classList.contains("invalid")) checkField(false);
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (checkField(true)) {
      // Назив града је исправан — наставите са слањем форме
    } else {
      input.focus();
    }
  });
})();
</script>"""

GRAD_LISTA_CORE_JS = r"""
  var CITIES = __CITIES_JSON__;
  var DIGRAPHS = { lj: "љ", nj: "њ", "dž": "џ", dz: "џ", dj: "ђ",
                   zh: "ж", ch: "ч", sh: "ш" };
  var LETTERS = { a: "а", b: "б", v: "в", g: "г", d: "д", "đ": "ђ", e: "е",
    "ž": "ж", z: "з", i: "и", j: "ј", k: "к", l: "л", m: "м", n: "н", o: "о",
    p: "п", r: "р", s: "с", t: "т", c: "ц", "ć": "ћ", u: "у", f: "ф", h: "х",
    "č": "ч", "š": "ш" };
  var CYR_MAP = { "А":"A","Б":"B","В":"V","Г":"G","Д":"D","Ђ":"Đ","Е":"E",
    "Ж":"Ž","З":"Z","И":"I","Ј":"J","К":"K","Л":"L","Љ":"Lj","М":"M","Н":"N",
    "Њ":"Nj","О":"O","П":"P","Р":"R","С":"S","Т":"T","Ћ":"Ć","У":"U","Ф":"F",
    "Х":"H","Ц":"C","Ч":"Č","Џ":"Dž","Ш":"Š","а":"a","б":"b","в":"v","г":"g",
    "д":"d","ђ":"đ","е":"e","ж":"ž","з":"z","и":"i","ј":"j","к":"k","л":"l",
    "љ":"lj","м":"m","н":"n","њ":"nj","о":"o","п":"p","р":"r","с":"s","т":"t",
    "ћ":"ć","у":"u","ф":"f","х":"h","ц":"c","ч":"č","џ":"dž","ш":"š" };

  function toCyrillic(text) {
    var s = text.toLowerCase().trim(), out = "", i = 0;
    while (i < s.length) {
      var two = s.slice(i, i + 2);
      if (DIGRAPHS[two]) { out += DIGRAPHS[two]; i += 2; }
      else { out += LETTERS[s[i]] || s[i]; i += 1; }
    }
    return out;
  }

  function toLatin(text) {
    return text.replace(/[А-яЂђЈјЉљЊњЋћЏџ]/g, function (ch) {
      return CYR_MAP[ch] || ch;
    });
  }

  function foldCyrillic(s) {
    return s.replace(/[шчж]/g, function (ch) {
      return ch === "ш" ? "с" : ch === "ч" ? "ц" : "з";
    });
  }

  var NAME_COUNTS = {};
  CITIES.forEach(function (c) {
    c._norm = toCyrillic(c.naziv);
    c._key = foldCyrillic(c._norm);
    NAME_COUNTS[c.naziv] = (NAME_COUNTS[c.naziv] || 0) + 1;
  });

  function usesCyrillic(query) {
    return /[а-яђјљњћџ]/i.test(query) || !/[a-zđžćčš]/i.test(query);
  }

  function findMatches(query, limit) {
    var raw = toCyrillic(query);
    if (!raw) return [];
    var q = foldCyrillic(raw);
    var ranked = [];
    CITIES.forEach(function (c) {
      var idx = c._key.indexOf(q);
      if (idx === 0) ranked.push([c._norm.indexOf(raw) === 0 ? 0 : 1, c]);
      else if (idx > 0) {
        var prev = c._key.charAt(idx - 1);
        ranked.push([prev === " " || prev === "-" || prev === "(" ? 2 : 3, c]);
      }
    });
    ranked.sort(function (a, b) {
      if (a[0] !== b[0]) return a[0] - b[0];
      var ta = cityTier(a[1]), tb = cityTier(b[1]);
      if (ta !== tb) return ta - tb;
      return a[1].naziv.localeCompare(b[1].naziv, "sr") || (a[1].id - b[1].id);
    });
    return ranked.slice(0, limit || 10).map(function (r) { return r[1]; });
  }

  function cityTier(city) {
    if (/000$/.test(city.zip)) return 0;
    if (/00$/.test(city.zip)) return 1;
    return 2;
  }

  function findExact(query) {
    var raw = toCyrillic(query);
    if (!raw) return null;
    var exact = CITIES.filter(function (c) { return c._norm === raw; });
    if (exact.length) return exact.length === 1 ? exact[0] : null;
    var q = foldCyrillic(raw);
    var folded = CITIES.filter(function (c) { return c._key === q; });
    return folded.length === 1 ? folded[0] : null;
  }

  function optionMeta(city, cyr) {
    if (NAME_COUNTS[city.naziv] > 1) {
      return (cyr ? city.opstina : toLatin(city.opstina)) + " · " + city.zip;
    }
    return city.zip;
  }
"""

GRAD_LISTA_SNIPPET_TEMPLATE = r"""<!-- Падајућа листа за град са подршком за ћирилицу и латиницу -->
<div class="city-field">
  <label for="city">Град</label>
  <input id="city" name="city" type="text" autocomplete="off"
         placeholder="Укуцајте град (нпр. Бео или Beo)"
         role="combobox" aria-autocomplete="list" aria-expanded="false"
         aria-controls="city-list">
  <ul id="city-list" role="listbox" aria-label="Предлози градова"></ul>
  <input id="city_id" name="city_id" type="hidden">
  <input id="city_latin" name="city_latin" type="hidden">
</div>
<div class="city-field">
  <label for="zip">Поштански број</label>
  <input id="zip" name="zip" type="text" inputmode="numeric">
</div>

<style>
.city-field { position: relative; margin-bottom: 12px; max-width: 340px; }
.city-field label { display: block; margin-bottom: 4px; font-weight: 600; }
.city-field input { width: 100%; padding: 8px 10px; box-sizing: border-box; }
#city-list { position: absolute; left: 0; right: 0; top: 100%; z-index: 10;
  margin: 2px 0 0; padding: 4px; list-style: none; background: #fff;
  border: 1px solid #ccc; border-radius: 6px; max-height: 240px; overflow-y: auto; }
#city-list:empty { display: none; }
#city-list li { display: flex; justify-content: space-between; gap: 12px;
  padding: 8px 10px; cursor: pointer; color: #111; border-radius: 4px; }
#city-list li[aria-selected="true"], #city-list li:hover { background: #e8e9fb; }
#city-list .meta { color: #666; font-size: 13px; white-space: nowrap; }
</style>

<script>
(function () {
__CORE_JS__

  var input = document.getElementById("city");
  var list = document.getElementById("city-list");
  var idInput = document.getElementById("city_id");
  var latInput = document.getElementById("city_latin");
  var zipInput = document.getElementById("zip");
  var active = -1;
  var matches = [];
  var blurTimer = null;
  var lastCityId = "";
  var zipDirty = false;

  function closeList() {
    list.innerHTML = "";
    input.setAttribute("aria-expanded", "false");
    active = -1;
  }

  function applyCity(city) {
    if (String(city.id) !== lastCityId || !zipDirty) {
      zipInput.value = city.zip;
      zipDirty = false;
    }
    lastCityId = String(city.id);
    idInput.value = city.id;
    latInput.value = city.name;
  }

  function choose(city) {
    clearTimeout(blurTimer);
    input.value = usesCyrillic(input.value) ? city.naziv : city.name;
    applyCity(city);
    closeList();
    input.focus();
  }

  input.addEventListener("input", function () {
    clearTimeout(blurTimer);
    idInput.value = "";
    latInput.value = "";
    var cyr = usesCyrillic(input.value);
    matches = findMatches(input.value);
    closeList();
    input.setAttribute("aria-expanded", matches.length ? "true" : "false");
    matches.forEach(function (city) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      var label = document.createElement("span");
      label.textContent = cyr ? city.naziv : city.name;
      var meta = document.createElement("span");
      meta.className = "meta";
      meta.textContent = optionMeta(city, cyr);
      li.appendChild(label);
      li.appendChild(meta);
      li.addEventListener("mousedown", function (e) {
        e.preventDefault();
        choose(city);
      });
      list.appendChild(li);
    });
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeList(); return; }
    if (!matches.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = e.key === "ArrowDown"
        ? (active + 1) % matches.length
        : (active - 1 + matches.length) % matches.length;
      Array.prototype.forEach.call(list.children, function (li, idx) {
        li.setAttribute("aria-selected", idx === active ? "true" : "false");
      });
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(matches[active]);
    }
  });

  input.addEventListener("blur", function () {
    // Унос се НЕ брише! Јединствен тачан назив повезује се са ID-јем.
    if (!idInput.value) {
      var exact = findExact(input.value);
      if (exact) applyCity(exact);
    }
    blurTimer = setTimeout(closeList, 150);
  });

  zipInput.addEventListener("input", function () {
    zipDirty = true;
  });
})();
</script>"""

ULICA_LISTA_CORE_JS = r"""
  var DIGRAPHS = { lj: "љ", nj: "њ", "dž": "џ", dz: "џ", dj: "ђ",
                   zh: "ж", ch: "ч", sh: "ш" };
  var LETTERS = { a: "а", b: "б", v: "в", g: "г", d: "д", "đ": "ђ", e: "е",
    "ž": "ж", z: "з", i: "и", j: "ј", k: "к", l: "л", m: "м", n: "н", o: "о",
    p: "п", r: "р", s: "с", t: "т", c: "ц", "ć": "ћ", u: "у", f: "ф", h: "х",
    "č": "ч", "š": "ш" };
  var CYR_MAP = { "А":"A","Б":"B","В":"V","Г":"G","Д":"D","Ђ":"Đ","Е":"E",
    "Ж":"Ž","З":"Z","И":"I","Ј":"J","К":"K","Л":"L","Љ":"Lj","М":"M","Н":"N",
    "Њ":"Nj","О":"O","П":"P","Р":"R","С":"S","Т":"T","Ћ":"Ć","У":"U","Ф":"F",
    "Х":"H","Ц":"C","Ч":"Č","Џ":"Dž","Ш":"Š","а":"a","б":"b","в":"v","г":"g",
    "д":"d","ђ":"đ","е":"e","ж":"ž","з":"z","и":"i","ј":"j","к":"k","л":"l",
    "љ":"lj","м":"m","н":"n","њ":"nj","о":"o","п":"p","р":"r","с":"s","т":"t",
    "ћ":"ć","у":"u","ф":"f","х":"h","ц":"c","ч":"č","џ":"dž","ш":"š" };

  function toCyrillic(text) {
    var s = text.toLowerCase().trim(), out = "", i = 0;
    while (i < s.length) {
      var two = s.slice(i, i + 2);
      if (DIGRAPHS[two]) { out += DIGRAPHS[two]; i += 2; }
      else { out += LETTERS[s[i]] || s[i]; i += 1; }
    }
    return out;
  }

  function toLatin(text) {
    return text.replace(/[А-яЂђЈјЉљЊњЋћЏџ]/g, function (ch) {
      return CYR_MAP[ch] || ch;
    });
  }

  function foldCyrillic(s) {
    return s.replace(/[шчж]/g, function (ch) {
      return ch === "ш" ? "с" : ch === "ч" ? "ц" : "з";
    });
  }

  function usesCyrillic(query) {
    return /[а-яђјљњћџ]/i.test(query) || !/[a-zđžćčš]/i.test(query);
  }

  function indexStreets(streets) {
    var byCity = {};
    streets.forEach(function (s) {
      s._norm = toCyrillic(s.naziv);
      s._key = foldCyrillic(s._norm);
      if (!byCity[s.city_id]) byCity[s.city_id] = [];
      byCity[s.city_id].push(s);
    });
    return byCity;
  }

  function findStreetMatches(byCity, cityId, query, limit) {
    var list = byCity[cityId] || [];
    var raw = toCyrillic(query);
    if (!raw) return [];
    var q = foldCyrillic(raw);
    var ranked = [];
    list.forEach(function (s) {
      var idx = s._key.indexOf(q);
      if (idx === 0) ranked.push([s._norm.indexOf(raw) === 0 ? 0 : 1, s]);
      else if (idx > 0) {
        var prev = s._key.charAt(idx - 1);
        ranked.push([prev === " " || prev === "-" || prev === "(" ? 2 : 3, s]);
      }
    });
    ranked.sort(function (a, b) {
      if (a[0] !== b[0]) return a[0] - b[0];
      return a[1].naziv.localeCompare(b[1].naziv, "sr") || (a[1].id - b[1].id);
    });
    return ranked.slice(0, limit || 10).map(function (r) { return r[1]; });
  }

  function findExactStreet(byCity, cityId, query) {
    var list = byCity[cityId] || [];
    var raw = toCyrillic(query);
    if (!raw) return null;
    var exact = list.filter(function (s) { return s._norm === raw; });
    if (exact.length) return exact.length === 1 ? exact[0] : null;
    var q = foldCyrillic(raw);
    var folded = list.filter(function (s) { return s._key === q; });
    return folded.length === 1 ? folded[0] : null;
  }
"""

ULICA_LISTA_SNIPPET_TEMPLATE = r"""<!doctype html>
<html lang="sr-Cyrl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Аутокомплетација улица на ћирилици и латиници</title>
</head>
<body>
<!-- Аутокомплетација улица по граду са подршком за ћирилицу и латиницу -->
<div class="street-field">
  <label for="street-city">Град</label>
  <select id="street-city" name="city_id"></select>
</div>
<div class="street-field">
  <label for="street">Улица</label>
  <input id="street" name="street" type="text" autocomplete="off"
         placeholder="Укуцајте улицу (нпр. Гагарина или Gagarina)"
         role="combobox" aria-autocomplete="list" aria-expanded="false"
         aria-controls="street-list">
  <ul id="street-list" role="listbox" aria-label="Предлози улица"></ul>
  <div id="street-note" class="street-note"></div>
  <input id="street_id" name="street_id" type="hidden">
  <input id="street_latin" name="street_latin" type="hidden">
  <input id="street_zip" name="zip" type="hidden">
</div>
<div class="street-field">
  <label for="house_no">Кућни број</label>
  <input id="house_no" name="house_no" type="text">
</div>

<style>
.street-field { position: relative; margin-bottom: 12px; max-width: 340px; }
.street-field label { display: block; margin-bottom: 4px; font-weight: 600; }
.street-field input, .street-field select { width: 100%; padding: 8px 10px; box-sizing: border-box; }
#street-list { position: absolute; left: 0; right: 0; top: 100%; z-index: 10;
  margin: 2px 0 0; padding: 4px; list-style: none; background: #fff;
  border: 1px solid #ccc; border-radius: 6px; max-height: 220px; overflow-y: auto; }
#street-list:empty { display: none; }
#street-list li { padding: 8px 10px; cursor: pointer; color: #111; border-radius: 4px; }
#street-list li[aria-selected="true"], #street-list li:hover { background: #e8e9fb; }
.street-note { font-size: 13px; color: #666; margin-top: 4px; }
</style>

<script>
(function () {
__CORE_JS__

  var citySelect = document.getElementById("street-city");
  var input = document.getElementById("street");
  var list = document.getElementById("street-list");
  var note = document.getElementById("street-note");
  var idInput = document.getElementById("street_id");
  var latInput = document.getElementById("street_latin");
  var zipInput = document.getElementById("street_zip");
  var byCity = {};
  var active = -1;
  var matches = [];
  var blurTimer = null;

  function init(streets) {
    byCity = indexStreets(streets);
    var cities = {};
    streets.forEach(function (s) {
      if (!cities[s.city_id]) cities[s.city_id] = { id: s.city_id, zip: s.zip, label: s.city_naziv || ("#" + s.city_id) };
    });
    Object.keys(cities).sort(function (a, b) {
      return cities[a].label.localeCompare(cities[b].label, "sr");
    }).forEach(function (id) {
      var opt = document.createElement("option");
      opt.value = id;
      opt.textContent = cities[id].label;
      citySelect.appendChild(opt);
    });
    if (cities[283]) citySelect.value = "283";
    syncZip();
  }

  function syncZip() {
    var opt = citySelect.options[citySelect.selectedIndex];
    var cityId = Number(citySelect.value);
    var first = (byCity[cityId] || [])[0];
    zipInput.value = first ? first.zip : "";
    resetStreet();
  }

  function resetStreet() {
    idInput.value = "";
    latInput.value = "";
    note.textContent = "";
  }

  function closeList() {
    list.innerHTML = "";
    input.setAttribute("aria-expanded", "false");
    active = -1;
  }

  function choose(street) {
    clearTimeout(blurTimer);
    input.value = usesCyrillic(input.value) ? street.naziv : street.name;
    idInput.value = street.id;
    latInput.value = street.name;
    zipInput.value = street.zip;
    note.textContent = "";
    closeList();
    input.focus();
  }

  citySelect.addEventListener("change", syncZip);

  input.addEventListener("input", function () {
    clearTimeout(blurTimer);
    resetStreet();
    var cyr = usesCyrillic(input.value);
    matches = findStreetMatches(byCity, Number(citySelect.value), input.value);
    closeList();
    input.setAttribute("aria-expanded", matches.length ? "true" : "false");
    matches.forEach(function (street) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.textContent = cyr ? street.naziv : street.name;
      li.addEventListener("mousedown", function (e) {
        e.preventDefault();
        choose(street);
      });
      list.appendChild(li);
    });
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeList(); return; }
    if (!matches.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = e.key === "ArrowDown"
        ? (active + 1) % matches.length
        : (active - 1 + matches.length) % matches.length;
      Array.prototype.forEach.call(list.children, function (li, idx) {
        li.setAttribute("aria-selected", idx === active ? "true" : "false");
      });
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(matches[active]);
    }
  });

  input.addEventListener("blur", function () {
    if (!idInput.value && input.value.trim()) {
      var exact = findExactStreet(byCity, Number(citySelect.value), input.value);
      if (exact) {
        choose(exact);
      } else {
        // Слободан унос ван регистра: текст се НЕ брише!
        latInput.value = toLatin(input.value.trim());
        note.textContent = "Улица није у регистру — унос је сачуван.";
      }
    }
    blurTimer = setTimeout(closeList, 150);
  });

  // Сачувајте ulice-srbija.json у исти директоријум као и ову HTML страницу.
  fetch("ulice-srbija.json")
    .then(function (r) { return r.json(); })
    .then(init);
})();
</script>
</body>
</html>"""


def load_gradovi():
    return json.loads(GRADOVI_PATH.read_text(encoding="utf-8"))

def grad_lista_snippet(cities):
    cities_json = json.dumps(cities, ensure_ascii=False, separators=(",", ":"))
    core_js = GRAD_LISTA_CORE_JS.replace("__CITIES_JSON__", cities_json)
    return GRAD_LISTA_SNIPPET_TEMPLATE.replace("__CORE_JS__", core_js)

def load_drzave():
    return json.loads(DRZAVE_PATH.read_text(encoding="utf-8"))

def drzava_lista_snippet(countries):
    countries_json = json.dumps(countries, ensure_ascii=False, separators=(",", ":"))
    core_js = DRZAVA_LISTA_CORE_JS.replace("__COUNTRIES_JSON__", countries_json)
    return DRZAVA_LISTA_SNIPPET_TEMPLATE.replace("__CORE_JS__", core_js)

def load_ulice():
    return json.loads(ULICE_PATH.read_text(encoding="utf-8"))

def ulica_lista_snippet():
    return html.escape(
        ULICA_LISTA_SNIPPET_TEMPLATE.replace("__CORE_JS__", ULICA_LISTA_CORE_JS),
        quote=False)

def demo_grad_lista():
    cities_json = json.dumps(load_gradovi(), ensure_ascii=False, separators=(",", ":"))
    core_js = GRAD_LISTA_CORE_JS.replace("__CITIES_JSON__", cities_json)
    demo_js = "\n(function () {\n" + core_js + r"""

  var form = document.getElementById("demo-form");
  var input = document.getElementById("demo-city");
  var list = document.getElementById("demo-city-list");
  var idInput = document.getElementById("demo-city-id");
  var latInput = document.getElementById("demo-city-latin");
  var zipInput = document.getElementById("demo-zip");
  var payload = document.getElementById("demo-payload");
  var message = document.getElementById("demo-message");
  var active = -1;
  var matches = [];
  var blurTimer = null;
  var lastCityId = "";
  var zipDirty = false;

  function applyCity(city) {
    if (String(city.id) !== lastCityId || !zipDirty) {
      zipInput.value = city.zip;
      zipDirty = false;
    }
    lastCityId = String(city.id);
    idInput.value = city.id;
    latInput.value = city.name;
  }

  function updatePayload() {
    payload.textContent = "city_id=" + (idInput.value || "—") +
      " · city=" + (input.value || "—") +
      " · city_latin=" + (latInput.value || "—") +
      " · zip=" + (zipInput.value || "—");
  }

  function setMessage(text, kind) {
    message.textContent = text;
    message.className = "demo-message" + (kind ? " " + kind : "");
  }

  function closeList() {
    list.innerHTML = "";
    input.setAttribute("aria-expanded", "false");
    active = -1;
  }

  function choose(city) {
    clearTimeout(blurTimer);
    input.value = usesCyrillic(input.value) ? city.naziv : city.name;
    applyCity(city);
    closeList();
    updatePayload();
    setMessage("Изабрано: „" + city.naziv + "“ / " + city.name +
               " (ID " + city.id + ", поштански број " + city.zip + ").", "ok");
    input.focus();
  }

  function render() {
    var cyr = usesCyrillic(input.value);
    list.innerHTML = "";
    active = -1;
    input.setAttribute("aria-expanded", matches.length ? "true" : "false");
    matches.forEach(function (city) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      var label = document.createElement("span");
      label.textContent = cyr ? city.naziv : city.name;
      var meta = document.createElement("span");
      meta.className = "meta";
      meta.textContent = optionMeta(city, cyr);
      li.appendChild(label);
      li.appendChild(meta);
      li.addEventListener("mousedown", function (e) {
        e.preventDefault();
        choose(city);
      });
      list.appendChild(li);
    });
  }

  input.addEventListener("input", function () {
    clearTimeout(blurTimer);
    idInput.value = "";
    latInput.value = "";
    setMessage("", "");
    matches = findMatches(input.value);
    render();
    updatePayload();
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeList(); return; }
    if (!matches.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = e.key === "ArrowDown"
        ? (active + 1) % matches.length
        : (active - 1 + matches.length) % matches.length;
      Array.prototype.forEach.call(list.children, function (li, idx) {
        li.setAttribute("aria-selected", idx === active ? "true" : "false");
      });
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(matches[active]);
    }
  });

  input.addEventListener("blur", function () {
    if (!idInput.value) {
      var exact = findExact(input.value);
      if (exact) {
        applyCity(exact);
        updatePayload();
      }
    }
    blurTimer = setTimeout(closeList, 150);
  });

  zipInput.addEventListener("input", function () {
    zipDirty = true;
    updatePayload();
  });

  document.querySelectorAll(".try-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      input.value = chip.getAttribute("data-q");
      input.dispatchEvent(new Event("input"));
      input.focus();
    });
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!idInput.value) {
      var exact = findExact(input.value);
      if (exact) {
        applyCity(exact);
        updatePayload();
      }
    }
    if (idInput.value) {
      setMessage("Град је повезан (city_id=" + idInput.value + ", zip=" +
                 zipInput.value + "). Наручбеница може да настави на доставу.", "ok");
    } else {
      setMessage("Изаберите град са листе. Претрага прихвата и ћирилицу и латиницу.", "err");
    }
  });

  function copyText(text, btn) {
    function done() {
      var old = btn.textContent;
      btn.textContent = "Копирано!";
      setTimeout(function () { btn.textContent = old; }, 2000);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done);
    } else {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      done();
    }
  }

  document.getElementById("copy-snippet").addEventListener("click", function () {
    copyText(document.getElementById("solution-code").textContent, this);
  });
  document.getElementById("copy-json").addEventListener("click", function () {
    copyText(JSON.stringify(CITIES.map(function (c) {
      return { id: c.id, naziv: c.naziv, name: c.name, zip: c.zip, opstina: c.opstina };
    })), this);
  });

  updatePayload();
})();
"""
    return {
        "chips": ' Брзи тест:\n<button type="button" class="try-chip" data-q="Бео">Бео</button>\n<button type="button" class="try-chip" data-q="Beo">Beo</button>\n<button type="button" class="try-chip" data-q="Аранђеловац">Аранђеловац</button>\n<button type="button" class="try-chip" data-q="Arandjelovac">Arandjelovac</button>\n<button type="button" class="try-chip" data-q="Нови Београд">Нови Београд</button>',
        "form": f'<form class="demo-form" id="demo-form" novalidate>\n<div class="demo-field">\n<label for="demo-city">Град</label>\n<div class="ac-wrap">\n<input id="demo-city" name="city" type="text" autocomplete="off" placeholder="Укуцајте град (нпр. Бео или Beo)…" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="demo-city-list">\n<ul id="demo-city-list" class="ac-list" role="listbox" aria-label="Предлози градова"></ul>\n</div>\n</div>\n<div class="demo-field">\n<label for="demo-zip">Поштански број</label>\n<input id="demo-zip" name="zip" type="text" inputmode="numeric" placeholder="нпр. 11070">\n</div>\n<input id="demo-city-id" name="city_id" type="hidden">\n<input id="demo-city-latin" name="city_latin" type="hidden">\n<div class="demo-actions">\n<button type="submit" class="btn-primary">Настави на доставу</button>\n</div>\n</form>\n<div class="demo-output">\n<div class="demo-output-title">Подаци који се шаљу на сервер</div>\n<code id="demo-payload">city_id=— · city=— · city_latin=— · zip=—</code>\n<div id="demo-message" class="demo-message" aria-live="polite"></div>\n</div>',
        "actions": '<a class="btn-secondary" href="../../gradovi-srbija.json" download="gradovi-srbija.json">Преузми JSON листу</a>\n<button type="button" id="copy-json" class="btn-secondary">Копирај JSON</button>\n<button type="button" id="copy-snippet" class="btn-secondary">Копирај решење</button>',
        "code": html.escape(grad_lista_snippet(load_gradovi()), quote=False),
        "demo_js": demo_js,
        "extra_scripts": '',
    }

def demo_drzava_lista():
    countries_json = json.dumps(load_drzave(), ensure_ascii=False, separators=(",", ":"))
    core_js = DRZAVA_LISTA_CORE_JS.replace("__COUNTRIES_JSON__", countries_json)
    demo_js = "\n(function () {\n" + core_js + r"""

  var form = document.getElementById("demo-form");
  var select = document.getElementById("demo-country");
  var latInput = document.getElementById("demo-country-latin");
  var payload = document.getElementById("demo-payload");
  var message = document.getElementById("demo-message");

  function selectedCountry() {
    return COUNTRIES.find(function (c) { return c.code === select.value; }) || null;
  }

  function updatePayload() {
    var c = selectedCountry();
    payload.textContent = "country=" + (c ? c.code : "—") +
      " · country_name=" + (c ? countryLabel(c) : "—") +
      " · country_latin=" + (c ? c.name : "—");
  }

  function setMessage(text, kind) {
    message.textContent = text;
    message.className = "demo-message" + (kind ? " " + kind : "");
  }

  populateSelect(select, "— Изаберите државу —");
  updatePayload();

  select.addEventListener("change", function () {
    setMessage("", "");
    updatePayload();
  });

  bindScriptToggle(document.getElementById("demo-script-toggle"), function (script) {
    populateSelect(select, script === "cyr" ? "— Изаберите државу —" : "— Select country —");
    updatePayload();
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var c = selectedCountry();
    if (c) {
      setMessage("Изабрана држава: „" + c.naziv + "“ / " + c.name +
                 " (ISO код " + c.code + "). Наручбеница може да настави.", "ok");
    } else {
      setMessage("Изаберите државу са листе.", "err");
    }
  });

  function copyText(text, btn) {
    function done() {
      var old = btn.textContent;
      btn.textContent = "Копирано!";
      setTimeout(function () { btn.textContent = old; }, 2000);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done);
    } else {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      done();
    }
  }

  document.getElementById("copy-snippet").addEventListener("click", function () {
    copyText(document.getElementById("solution-code").textContent, this);
  });
  document.getElementById("copy-json").addEventListener("click", function () {
    copyText(JSON.stringify(COUNTRIES), this);
  });
})();
"""
    return {
        "chips": '',
        "form": f'<form class="demo-form" id="demo-form" novalidate>\n<div class="demo-field">\n<div class="country-label-row">\n<label for="demo-country">Држава</label>\n<div class="script-toggle" id="demo-script-toggle" role="group" aria-label="Избор писма">\n<button type="button" data-script="cyr" class="active" aria-pressed="true">Ћир</button>\n<button type="button" data-script="lat" aria-pressed="false">Lat</button>\n</div>\n</div>\n<select id="demo-country" name="country"></select>\n<input id="demo-country-latin" name="country_latin" type="hidden">\n</div>\n<div class="demo-actions">\n<button type="submit" class="btn-primary">Настави на доставу</button>\n</div>\n</form>\n<div class="demo-output">\n<div class="demo-output-title">Подаци који се шаљу на сервер</div>\n<code id="demo-payload">country=— · country_name=— · country_latin=—</code>\n<div id="demo-message" class="demo-message" aria-live="polite"></div>\n</div>',
        "actions": '<a class="btn-secondary" href="../../drzave.json" download="drzave.json">Преузми JSON листу</a>\n<button type="button" id="copy-json" class="btn-secondary">Копирај JSON</button>\n<button type="button" id="copy-snippet" class="btn-secondary">Копирај решење</button>',
        "code": html.escape(drzava_lista_snippet(load_drzave()), quote=False),
        "demo_js": demo_js,
        "extra_scripts": '',
    }

def demo_ulica_lista():
    demo_js = "\n(function () {\n" + ULICA_LISTA_CORE_JS + r"""

  var STREETS = window.ULICE_SRBIJA || [];
  var byCity = indexStreets(STREETS);
  var citySelect = document.getElementById("demo-street-city");
  var input = document.getElementById("demo-street");
  var list = document.getElementById("demo-street-list");
  var note = document.getElementById("demo-street-note");
  var houseInput = document.getElementById("demo-house-no");
  var idInput = document.getElementById("demo-street-id");
  var latInput = document.getElementById("demo-street-latin");
  var zipInput = document.getElementById("demo-street-zip");
  var payload = document.getElementById("demo-payload");
  var message = document.getElementById("demo-message");
  var active = -1;
  var matches = [];
  var blurTimer = null;

  var cities = {};
  STREETS.forEach(function (s) {
    if (!cities[s.city_id]) {
      cities[s.city_id] = { id: s.city_id, naziv: s.city_naziv, opstina: s.city_opstina };
    }
  });

  function cityLabel(c) {
    return c.opstina && c.opstina !== c.naziv ? c.naziv + " (" + c.opstina + ")" : c.naziv;
  }

  Object.keys(cities).sort(function (a, b) {
    return cities[a].naziv.localeCompare(cities[b].naziv, "sr");
  }).forEach(function (id) {
    var opt = document.createElement("option");
    opt.value = id;
    opt.textContent = cityLabel(cities[id]);
    citySelect.appendChild(opt);
  });
  citySelect.value = cities[283] ? "283" : Object.keys(cities)[0];

  function updatePayload() {
    payload.textContent = "city_id=" + (citySelect.value || "—") +
      " · street_id=" + (idInput.value || "—") +
      " · street=" + (input.value || "—") +
      " · street_latin=" + (latInput.value || "—") +
      " · zip=" + (zipInput.value || "—") +
      " · house_no=" + (houseInput.value || "—");
  }

  function setMessage(text, kind) {
    message.textContent = text;
    message.className = "demo-message" + (kind ? " " + kind : "");
  }

  function resetStreet() {
    idInput.value = "";
    latInput.value = "";
    note.textContent = "";
  }

  function syncZip() {
    var first = (byCity[Number(citySelect.value)] || [])[0];
    zipInput.value = first ? first.zip : "";
    resetStreet();
    updatePayload();
  }

  function closeList() {
    list.innerHTML = "";
    input.setAttribute("aria-expanded", "false");
    active = -1;
  }

  function choose(street) {
    clearTimeout(blurTimer);
    input.value = usesCyrillic(input.value) ? street.naziv : street.name;
    idInput.value = street.id;
    latInput.value = street.name;
    zipInput.value = street.zip;
    note.textContent = "";
    closeList();
    setMessage("", "");
    updatePayload();
    input.focus();
  }

  citySelect.addEventListener("change", function () {
    setMessage("", "");
    syncZip();
  });

  input.addEventListener("input", function () {
    clearTimeout(blurTimer);
    resetStreet();
    setMessage("", "");
    var cyr = usesCyrillic(input.value);
    matches = findStreetMatches(byCity, Number(citySelect.value), input.value);
    closeList();
    input.setAttribute("aria-expanded", matches.length ? "true" : "false");
    matches.forEach(function (street) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.textContent = cyr ? street.naziv : street.name;
      li.addEventListener("mousedown", function (e) {
        e.preventDefault();
        choose(street);
      });
      list.appendChild(li);
    });
    updatePayload();
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeList(); return; }
    if (!matches.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = e.key === "ArrowDown"
        ? (active + 1) % matches.length
        : (active - 1 + matches.length) % matches.length;
      Array.prototype.forEach.call(list.children, function (li, idx) {
        li.setAttribute("aria-selected", idx === active ? "true" : "false");
      });
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(matches[active]);
    }
  });

  function handleFreeText() {
    if (!idInput.value && input.value.trim()) {
      var exact = findExactStreet(byCity, Number(citySelect.value), input.value);
      if (exact) {
        choose(exact);
      } else {
        latInput.value = toLatin(input.value.trim());
        note.textContent = "Улица није у регистру — унос је сачуван.";
      }
    }
  }

  input.addEventListener("blur", function () {
    handleFreeText();
    blurTimer = setTimeout(closeList, 150);
  });

  houseInput.addEventListener("input", updatePayload);

  document.querySelectorAll(".try-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      if (chip.getAttribute("data-city")) {
        citySelect.value = chip.getAttribute("data-city");
        syncZip();
      }
      input.value = chip.getAttribute("data-q");
      input.dispatchEvent(new Event("input"));
      input.focus();
    });
  });

  document.getElementById("demo-form").addEventListener("submit", function (e) {
    e.preventDefault();
    clearTimeout(blurTimer);
    handleFreeText();
    updatePayload();
    var streetVal = input.value.trim();
    var houseVal = houseInput.value.trim();
    if (!streetVal || !houseVal) {
      setMessage("Унесите улицу и кућни број.", "err");
      return;
    }
    if (idInput.value) {
      setMessage("Улица је из регистра (street_id=" + idInput.value + "). Адреса је сачувана.", "ok");
    } else {
      setMessage("Улица није у регистру — унос је сачуван као слободан текст („" + streetVal + "“).", "ok");
    }
  });

  function copyText(text, btn) {
    function done() {
      var old = btn.textContent;
      btn.textContent = "Копирано!";
      setTimeout(function () { btn.textContent = old; }, 2000);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done);
    } else {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      done();
    }
  }

  document.getElementById("copy-snippet").addEventListener("click", function () {
    copyText(document.getElementById("solution-code").textContent, this);
  });
  document.getElementById("copy-json").addEventListener("click", function () {
    copyText(JSON.stringify(STREETS), this);
  });

  syncZip();
})();
"""
    return {
        "chips": ' Брзи тест:\n<button type="button" class="try-chip" data-city="283" data-q="Булевар краља Александра">Београд: Булевар краља Александра</button>\n<button type="button" class="try-chip" data-city="1706" data-q="Гагарина">Нови Београд: Гагарина</button>\n<button type="button" class="try-chip" data-city="1706" data-q="Gagarina">Novi Beograd: Gagarina</button>\n<button type="button" class="try-chip" data-city="283" data-q="Bulevar kralja Aleksandra">Београд: Bulevar kralja Aleksandra (ASCII)</button>\n<button type="button" class="try-chip" data-city="283" data-q="НепостојећаУлица">Улица ван регистра</button>',
        "form": f'<form class="demo-form streets-form" id="demo-form" novalidate>\n<div class="demo-field">\n<label for="demo-street-city">Град</label>\n<select id="demo-street-city" name="city_id"></select>\n</div>\n<div class="demo-field">\n<label for="demo-street">Улица</label>\n<div class="ac-wrap">\n<input id="demo-street" name="street" type="text" autocomplete="off" placeholder="Укуцајте улицу…" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="demo-street-list">\n<ul id="demo-street-list" class="ac-list" role="listbox" aria-label="Предлози улица"></ul>\n</div>\n<div id="demo-street-note" class="street-note"></div>\n</div>\n<div class="demo-field">\n<label for="demo-house-no">Кућни број</label>\n<input id="demo-house-no" name="house_no" type="text" placeholder="нпр. 1">\n</div>\n<input id="demo-street-id" name="street_id" type="hidden">\n<input id="demo-street-latin" name="street_latin" type="hidden">\n<input id="demo-street-zip" name="zip" type="hidden">\n<div class="demo-actions">\n<button type="submit" class="btn-primary">Настави на доставу</button>\n</div>\n</form>\n<div class="demo-output">\n<div class="demo-output-title">Подаци који се шаљу на сервер</div>\n<code id="demo-payload">city_id=— · street_id=— · street=— · street_latin=— · zip=— · house_no=—</code>\n<div id="demo-message" class="demo-message" aria-live="polite"></div>\n</div>',
        "actions": '<a class="btn-secondary" href="../../ulice-srbija.json" download="ulice-srbija.json">Преузми JSON листу</a>\n<button type="button" id="copy-json" class="btn-secondary">Копирај JSON</button>\n<button type="button" id="copy-snippet" class="btn-secondary">Копирај решење</button>',
        "code": html.escape(ULICA_LISTA_SNIPPET_TEMPLATE.replace("__CORE_JS__", ULICA_LISTA_CORE_JS), quote=False),
        "demo_js": demo_js,
        "extra_scripts": '<script src="../../ulice-data.js"></script>\n',
    }

def demo_ime_prezime_provera():
    demo_js = r"""
(function () {
  var form = document.getElementById("demo-form");
  var submitBtn = form.querySelector('button[type="submit"]');
  var payload = document.getElementById("demo-payload");
  var message = document.getElementById("demo-message");
  var fields = [
    { input: document.getElementById("demo-first-name"), label: "Име" },
    { input: document.getElementById("demo-last-name"), label: "Презиме" }
  ];

  function errorEl(field) {
    return document.getElementById(field.input.id + "-error");
  }

  function updatePayload() {
    var first = document.getElementById("demo-first-name").value.trim();
    var last = document.getElementById("demo-last-name").value.trim();
    payload.textContent = "first_name=" + (first || "—") +
      " · last_name=" + (last || "—");
  }

  function setMessage(text, kind) {
    message.textContent = text;
    message.className = "demo-message" + (kind ? " " + kind : "");
  }

  function checkField(field, trimValue) {
    if (trimValue) field.input.value = field.input.value.trim();
    var ok = field.input.checkValidity();
    field.input.classList.toggle("invalid", !ok);
    field.input.setAttribute("aria-invalid", ok ? "false" : "true");
    var text = "";
    if (!ok) {
      text = field.input.validity.valueMissing
        ? "Поље је обавезно"
        : "Само слова, размак, цртица и апостроф";
    }
    errorEl(field).textContent = text;
    return ok;
  }

  fields.forEach(function (field) {
    field.input.addEventListener("blur", function (e) {
      if (e.relatedTarget === submitBtn) return;
      checkField(field, true);
      updatePayload();
    });
    field.input.addEventListener("input", function () {
      if (field.input.classList.contains("invalid")) checkField(field, false);
      setMessage("", "");
      updatePayload();
    });
  });

  document.querySelectorAll(".try-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      document.getElementById("demo-first-name").value = chip.getAttribute("data-first");
      document.getElementById("demo-last-name").value = chip.getAttribute("data-last");
      var results = fields.map(function (field) { return checkField(field, true); });
      updatePayload();
      if (results.every(Boolean)) {
        var first = document.getElementById("demo-first-name").value;
        var last = document.getElementById("demo-last-name").value;
        setMessage("Унос је исправан: „" + first + " " + last +
                   "“. Наручбеница може да настави.", "ok");
      } else {
        setMessage("Исправите означена поља пре наставка.", "err");
      }
    });
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var results = fields.map(function (field) { return checkField(field, true); });
    updatePayload();
    if (results.every(Boolean)) {
      var first = document.getElementById("demo-first-name").value;
      var last = document.getElementById("demo-last-name").value;
      setMessage("Унос је исправан: „" + first + " " + last +
                 "“. Наручбеница може да настави.", "ok");
    } else {
      setMessage("Исправите означена поља пре наставка.", "err");
      var firstBad = fields.filter(function (f) {
        return f.input.classList.contains("invalid");
      })[0];
      if (firstBad) firstBad.input.focus();
    }
  });

  document.getElementById("copy-snippet").addEventListener("click", function () {
    var btn = this;
    var text = document.getElementById("solution-code").textContent;
    function done() {
      var old = btn.textContent;
      btn.textContent = "Копирано!";
      setTimeout(function () { btn.textContent = old; }, 2000);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done);
    } else {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      done();
    }
  });

  updatePayload();
})();
"""
    return {
        "chips": ' Брзи тест:\n<button type="button" class="try-chip" data-first="Радојица" data-last="Мали">Радојица Мали</button>\n<button type="button" class="try-chip" data-first="Ђорђе" data-last="Ђорђевић">Ђорђе Ђорђевић</button>\n<button type="button" class="try-chip" data-first="Djordje" data-last="Djordjevic">Djordje Djordjevic</button>\n<button type="button" class="try-chip" data-first="Ana-Marija" data-last="O\'Connor">Ana-Marija O\'Connor</button>\n<button type="button" class="try-chip" data-first="Радојица1" data-last="Мали">Радојица1 (грешка)</button>\n<button type="button" class="try-chip" data-first="" data-last="">Празна поља (грешка)</button>',
        "form": f'<form class="demo-form names-form" id="demo-form" novalidate>\n<div class="demo-field">\n<label for="demo-first-name">Име</label>\n<input id="demo-first-name" name="first_name" type="text" required autocomplete="given-name" pattern="{esc(NAME_PATTERN_RANGES)}" placeholder="нпр. Радојица" aria-describedby="demo-first-name-error">\n<div class="field-error" id="demo-first-name-error"></div>\n</div>\n<div class="demo-field">\n<label for="demo-last-name">Презиме</label>\n<input id="demo-last-name" name="last_name" type="text" required autocomplete="family-name" pattern="{esc(NAME_PATTERN_RANGES)}" placeholder="нпр. Мали" aria-describedby="demo-last-name-error">\n<div class="field-error" id="demo-last-name-error"></div>\n</div>\n<div class="demo-actions">\n<button type="submit" class="btn-primary">Провери</button>\n</div>\n</form>\n<div class="demo-output">\n<div class="demo-output-title">Подаци који се шаљу на сервер</div>\n<code id="demo-payload">first_name=— · last_name=—</code>\n<div id="demo-message" class="demo-message" aria-live="polite"></div>\n</div>',
        "actions": '<button type="button" id="copy-snippet" class="btn-secondary">Копирај решење</button>',
        "code": html.escape(IME_PREZIME_SNIPPET_TEMPLATE.replace("__NAME_PATTERN__", NAME_PATTERN_RANGES), quote=False),
        "demo_js": demo_js,
        "extra_scripts": '',
    }

def demo_ulica_provera():
    demo_js = r"""
(function () {
  var form = document.getElementById("demo-form");
  var submitBtn = form.querySelector('button[type="submit"]');
  var input = document.getElementById("demo-address");
  var errorEl = document.getElementById("demo-address-error");
  var payload = document.getElementById("demo-payload");
  var message = document.getElementById("demo-message");
  var letterRe = /[A-Za-zČĆŽŠĐčćžšđА-Яа-яЂђЈјЉљЊњЋћЏџ]/;

  function updatePayload() {
    var val = input.value.trim();
    payload.textContent = "address=" + (val || "—");
  }

  function setMessage(text, kind) {
    message.textContent = text;
    message.className = "demo-message" + (kind ? " " + kind : "");
  }

  function checkField(trimValue) {
    if (trimValue) input.value = input.value.trim();
    var ok = input.checkValidity();
    input.classList.toggle("invalid", !ok);
    input.setAttribute("aria-invalid", ok ? "false" : "true");
    var text = "";
    if (!ok) {
      if (input.validity.valueMissing) {
        text = "Поље је обавезно";
      } else if (!letterRe.test(input.value)) {
        text = "Унесите улицу (барем једно слово)";
      } else {
        text = "Недозвољен знак у адреси";
      }
    }
    errorEl.textContent = text;
    return ok;
  }

  function showResult() {
    updatePayload();
    if (checkField(true)) {
      setMessage("Унос је исправан: „" + input.value +
                 "“. Наручбеница може да настави.", "ok");
      return true;
    }
    setMessage("Исправите означено поље пре наставка.", "err");
    return false;
  }

  input.addEventListener("blur", function (e) {
    if (e.relatedTarget === submitBtn) return;
    checkField(true);
    updatePayload();
  });
  input.addEventListener("input", function () {
    if (input.classList.contains("invalid")) checkField(false);
    setMessage("", "");
    updatePayload();
  });

  document.querySelectorAll(".try-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      input.value = chip.getAttribute("data-q");
      if (!showResult()) input.focus();
    });
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!showResult()) input.focus();
  });

  document.getElementById("copy-snippet").addEventListener("click", function () {
    var btn = this;
    var text = document.getElementById("solution-code").textContent;
    function done() {
      var old = btn.textContent;
      btn.textContent = "Копирано!";
      setTimeout(function () { btn.textContent = old; }, 2000);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done);
    } else {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      done();
    }
  });

  updatePayload();
})();
"""
    return {
        "chips": ' Брзи тест:\n<button type="button" class="try-chip" data-q="Јурија Гагарина 1">Јурија Гагарина 1</button>\n<button type="button" class="try-chip" data-q="Bulevar kralja Aleksandra 73/1">Bulevar kralja Aleksandra 73/1</button>\n<button type="button" class="try-chip" data-q="Ћира Благојевића 12а">Ћира Благојевића 12а</button>\n<button type="button" class="try-chip" data-q="1. маја 14">1. маја 14</button>\n<button type="button" class="try-chip" data-q="15">15 (само број)</button>\n<button type="button" class="try-chip" data-q="!!!">!!! (само знаци)</button>\n<button type="button" class="try-chip" data-q="">Празно поље</button>',
        "form": f'<form class="demo-form address-form" id="demo-form" novalidate>\n<div class="demo-field">\n<label for="demo-address">Улица и број</label>\n<input id="demo-address" name="address" type="text" required autocomplete="street-address" pattern="{esc(ADDRESS_PATTERN_RANGES)}" placeholder="нпр. Јурија Гагарина 1" aria-describedby="demo-address-error">\n<div class="field-error" id="demo-address-error"></div>\n</div>\n<div class="demo-actions">\n<button type="submit" class="btn-primary">Провери</button>\n</div>\n</form>\n<div class="demo-output">\n<div class="demo-output-title">Подаци који се шаљу на сервер</div>\n<code id="demo-payload">address=—</code>\n<div id="demo-message" class="demo-message" aria-live="polite"></div>\n</div>',
        "actions": '<button type="button" id="copy-snippet" class="btn-secondary">Копирај решење</button>',
        "code": html.escape(ULICA_PROVERA_SNIPPET_TEMPLATE.replace("__ADDRESS_PATTERN__", ADDRESS_PATTERN_RANGES), quote=False),
        "demo_js": demo_js,
        "extra_scripts": '',
    }

def demo_grad_provera():
    demo_js = r"""
(function () {
  var form = document.getElementById("demo-form");
  var submitBtn = form.querySelector('button[type="submit"]');
  var input = document.getElementById("demo-city");
  var errorEl = document.getElementById("demo-city-error");
  var payload = document.getElementById("demo-payload");
  var message = document.getElementById("demo-message");

  function updatePayload() {
    var val = input.value.trim();
    payload.textContent = "city=" + (val || "—");
  }

  function setMessage(text, kind) {
    message.textContent = text;
    message.className = "demo-message" + (kind ? " " + kind : "");
  }

  function checkField(trimValue) {
    if (trimValue) input.value = input.value.trim();
    var ok = input.checkValidity();
    input.classList.toggle("invalid", !ok);
    input.setAttribute("aria-invalid", ok ? "false" : "true");
    var text = "";
    if (!ok) {
      text = input.validity.valueMissing
        ? "Поље је обавезно"
        : "Само слова, размак, цртица и апостроф";
    }
    errorEl.textContent = text;
    return ok;
  }

  function showResult() {
    updatePayload();
    if (checkField(true)) {
      setMessage("Унос је исправан: „" + input.value +
                 "“. Наручбеница може да настави.", "ok");
      return true;
    }
    setMessage("Исправите означено поље пре наставка.", "err");
    return false;
  }

  input.addEventListener("blur", function (e) {
    if (e.relatedTarget === submitBtn) return;
    checkField(true);
    updatePayload();
  });
  input.addEventListener("input", function () {
    if (input.classList.contains("invalid")) checkField(false);
    setMessage("", "");
    updatePayload();
  });

  document.querySelectorAll(".try-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      input.value = chip.getAttribute("data-q");
      if (!showResult()) input.focus();
    });
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!showResult()) input.focus();
  });

  document.getElementById("copy-snippet").addEventListener("click", function () {
    var btn = this;
    var text = document.getElementById("solution-code").textContent;
    function done() {
      var old = btn.textContent;
      btn.textContent = "Копирано!";
      setTimeout(function () { btn.textContent = old; }, 2000);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done);
    } else {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      done();
    }
  });

  updatePayload();
})();
"""
    return {
        "chips": ' Брзи тест:\n<button type="button" class="try-chip" data-q="Београд">Београд</button>\n<button type="button" class="try-chip" data-q="Нови Сад">Нови Сад</button>\n<button type="button" class="try-chip" data-q="Врњачка Бања">Врњачка Бања</button>\n<button type="button" class="try-chip" data-q="Zlatibor">Zlatibor</button>\n<button type="button" class="try-chip" data-q="Baden-Baden">Baden-Baden</button>\n<button type="button" class="try-chip" data-q="Београд1">Београд1 (грешка)</button>\n<button type="button" class="try-chip" data-q="11000">11000 (грешка)</button>\n<button type="button" class="try-chip" data-q="">Празно поље</button>',
        "form": f'<form class="demo-form city-form" id="demo-form" novalidate>\n<div class="demo-field">\n<label for="demo-city">Град</label>\n<input id="demo-city" name="city" type="text" required autocomplete="address-level2" pattern="{esc(NAME_PATTERN_RANGES)}" placeholder="нпр. Београд" aria-describedby="demo-city-error">\n<div class="field-error" id="demo-city-error"></div>\n</div>\n<div class="demo-actions">\n<button type="submit" class="btn-primary">Провери</button>\n</div>\n</form>\n<div class="demo-output">\n<div class="demo-output-title">Подаци који се шаљу на сервер</div>\n<code id="demo-payload">city=—</code>\n<div id="demo-message" class="demo-message" aria-live="polite"></div>\n</div>',
        "actions": '<button type="button" id="copy-snippet" class="btn-secondary">Копирај решење</button>',
        "code": html.escape(GRAD_PROVERA_SNIPPET_TEMPLATE.replace("__NAME_PATTERN__", NAME_PATTERN_RANGES), quote=False),
        "demo_js": demo_js,
        "extra_scripts": '',
    }


DEMOS = {
    "grad_lista": demo_grad_lista,
    "drzava_lista": demo_drzava_lista,
    "ulica_lista": demo_ulica_lista,
    "ime_prezime_provera": demo_ime_prezime_provera,
    "ulica_provera": demo_ulica_provera,
    "grad_provera": demo_grad_provera,
}
