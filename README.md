# Playoff

[![Stable release](https://img.shields.io/github/v/release/pihrt-com/playoff?display_name=tag&sort=semver&label=stable)](https://github.com/pihrt-com/playoff/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/pihrt-com/playoff/total?label=downloads&logo=github)](https://github.com/pihrt-com/playoff/releases)
[![Tests](https://img.shields.io/github/actions/workflow/status/pihrt-com/playoff/tests.yml?branch=main&event=push&label=tests&logo=githubactions)](https://github.com/pihrt-com/playoff/actions/workflows/tests.yml?query=branch%3Amain)
[![License](https://img.shields.io/github/license/pihrt-com/playoff?label=license)](https://github.com/pihrt-com/playoff/blob/main/LICENSE)

Zde naleznete aplikaci pro MS Windows (instalace i portable verze), dokumentaci hardware (zapojení, 3D modely, STL soubory) a firmware pro Arduino.

V aplikaci lze generovat pavouka až pro 28 týmů. Levým tlačítkem zadáváme číslo nebo název týmu, pravým tlačítkem postupujeme tým do dalšího kola. Výsledný pavouk lze uložit, načíst, exportovat do PDF a propojit se startovními semafory. Nebo se lze přepnout do řežimu měření časů jednotlivých kol. Pokud je kolo kratší než 10 vteřin je podbarvené pole červené. Nejkratší čas v kolech je podbarven zeleně.

Import pro předkolo používá výsledky soutěžního systému [ROBO](https://github.com/pihrt-com/robo).

## Aktuální změny – 16. 12. 2026

16. 12. 2026 — `GitHub/playoff/Playoff app`: Dialog Pojmenování týmů už po zavření neuchovává obsluhu kolečka myši nad zničeným posuvníkem. Přepnutí zámku vždy překreslí pavouka, takže se přímé úpravy po zamknutí ihned zablokují a po odemknutí znovu zpřístupní. Průvodce Příprava soutěže má vlastní ikonu v Nastavení. Aktualizace vyžaduje SHA-256, velikost instalátoru a přesnou HTTPS adresu oficiálního GitHub release; při chybějícím nebo cizím údaji se nespustí.

Kontrola aktualizace při spuštění nyní probíhá na pozadí bez hlášení, pokud je aplikace aktuální nebo není dostupný internet. Ruční položka `Nastavení → Kontrola aktualizace` nadále zobrazí výsledek a případnou chybu připojení.

Přepnutí PLAYOFF/LAPS s připojenou bránou nyní spustí potvrzovanou synchronizaci. Indikátor GATE je během ní žlutý a START nelze odeslat, dokud brána nepotvrdí nový režim. Nastavení panelů i samostatný TEST ID-1 až TEST ID-4 probíhají na pozadí; tlačítko testu ukazuje průběh a po dokončení se výsledek objeví v horní liště a Debugu.

Hlavní okno i USB dialog se přizpůsobují dostupné pracovní ploše. Rozsáhlý USB dialog má při menší výšce svislý posuvník, takže jsou dostupná všechna zařízení i tlačítka na notebooku nebo projektoru s nižším rozlišením.

Nabídka Nastavení obsahuje průvodce `Příprava soutěže…` pro vytvoření pavouka, pojmenování týmů, ověření USB zařízení, potvrzený zkušební START a uložení konfigurace. Akce `Smazat jen obsah` a `Vymazat všechno` vyžadují potvrzení. Stav `EDITACE UZAMČENA` v horní liště vysvětluje, že jsou chráněny přímé úpravy pavouka, postupů, výsledků a záhlaví, zatímco USB, LAPS, ukládání a export zůstávají dostupné.

Složka `GitHub/playoff/ROBO generátor pozadí` obsahuje samostatný program `ROBO_Generator.exe`, který po zadání roku vytvoří obrázek PNG 1920 × 1080 px s nápisem ROBO a rokem v dolní části. Obrázek načtěte v Playoff příkazem `Nastavení → Načíst pozadí`.

Firmware `Arduino/matrix display/fw1.2` pokrývá všechny znaky použité v názvech škol a jménech soutěžících v seznamu ROBO 2025 pro CZ, DE, HR, CHN, SK a TR. Oproti verzi 1.1 doplňuje chorvatské `Ć/ć`, slovenské `Ľ/ľ` a diakritiku v pevné části příkazu `FIX:`. Záznamy čínských týmů jsou ve zdrojovém seznamu zapsané latinkou. Kontrola GitHub Actions ověřuje názvy vydání proti číslům verzí při vytvoření či úpravě vydání a při změnách hlavní větve.

V Playoff 1.0.43 lze kliknutím přejmenovat jednotlivá modrá záhlaví tabulek LAPS samostatně pro A a B. Změny se ukládají do nastavení i projektu a zobrazí se také v exportu PDF.

Firmware `Arduino/gate semaphore/fw1.9` vytváří na pinu 46 Arduina Mega obdélníkový signál přibližně 1 kHz pro vstup zesilovače. Časovač jej generuje nezávisle na přerušení při aktualizaci RGB LED. Signál sleduje společné pípání obou drah, zatímco pin 26 nadále ovládá aktivní pípák. Pin 46 není určen pro přímé připojení reproduktoru; vstup zesilovače musí být vhodný pro logický signál 0–5 V a mít společnou zem s Arduinem. Předchozí firmware 1.8 používá pin 28.

Playoff 1.0.41 přidává nastavení zvuků pro PLAYOFF, LAPS, PROMO, provozní kliknutí a změny spojení USB. Nastavení lze přenést v ZIPu s vlastními zvuky a obrázkovým pozadím.

Playoff 1.0.42 umožňuje vybrat a přidat více zvukových souborů najednou. Tlačítko Stop zvuku v horní liště a v dialogu Zvuky zastaví právě přehrávané zvuky.

### Zvuky a přenos nastavení

V nabídce **Nastavení → Zvuky** zvolte vestavěné pípnutí nebo přidejte vlastní WAV či MP3 na kartě **Knihovna zvuků**. Události jsou ve výchozím stavu vypnuté. U každé lze samostatně nastavit zvuk a hlasitost 0–100 %. **Test** přehraje vybraný zvuk i u vypnuté události. Upozornění LAPS zazní nejvýše jednou v každém cyklu, pokud je předstih kratší než celý odpočet.

**Uložit do souboru (pouze nastavení)** vytvoří soubor .setup nebo JSON se stavem soutěže, volbami zvuků a odkazy na místní média. **Uložit do složky (ZIP)** přibalí celou knihovnu vlastních zvuků a právě použité obrázkové pozadí. Na druhém počítači otevřete ZIP příkazem **Načíst ze souboru**, který přijímá i původní .setup nebo JSON. Export může obsahovat uložený klíč ROBO a údaje soutěžících.

## Aplikace

Magnetická tabule (takto to nemá vypadat)

[![](https://github.com/pihrt-com/playoff/blob/main/Example/table.jpg?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/table.jpg)

App (takto vypadá okno aplikace)

[![](https://github.com/pihrt-com/playoff/blob/main/Example/ex1.png?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/ex1.png)

[![](https://github.com/pihrt-com/playoff/blob/main/Example/ex9.png?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/ex9.png)

## Opakovaný odpočet v režimu LAPS

Volba „Povolit odpočet“ zobrazuje časovač také v režimu LAPS, kde je umístěný dole uprostřed nad poli A a B. Pravým tlačítkem se nastavuje společný interval `MM:SS`; levým tlačítkem se odpočet spustí od maxima nebo se na maximum kdykoliv vrátí a znovu spustí.

Po dosažení nuly se nastavený interval automaticky obnoví a začne další cyklus. Během posledních 10 sekund se pozadí střídá mezi černou a červenou, zatímco text zůstává bílý. Vypnutí volby nebo přepnutí z režimu LAPS cyklus zastaví. Jednorázové spouštění odpočtu v režimu PLAYOFF přes START/OK zůstává beze změny.

V horní liště LAPS jsou samostatná tlačítka `SMAZAT` pro A a B a mezi nimi červené tlačítko `SMAZAT A+B`. Společná akce po potvrzení smaže záznamy obou drah právě zobrazené dvojice a obnoví jejich číslování jízd od jedničky. Úplné vymazání výsledků všech dvojic je dostupné v podmenu `Nastavení → LAPS` a provede je také hlavní akce `Vymazat všechno`.

Původní položka exportu se jmenuje `Export do PDF PLAYOFF`. Nová položka `Export do PDF LAPS` uloží jednu stránku pro každý nastavený tým se všemi jeho jízdami. Tabulka používá stejné sloupce a barevné rozlišení jako aplikace, ale neobsahuje ovládací tlačítka.

## Průběžný čas na LED displejích

V nabídce Nastavení lze volbou „Měřit a zobrazit čas kola“ zapnout měření drah A a B. Zatržítko „Odesílat na LED průběžný čas“ navíc zapne pravidelné odesílání běžícího času na příslušný LED displej.

Položka „Rychlost obnovování“ nabízí intervaly od 0,1 s do 1,0 s. Každý displej se aktualizuje jen po dobu běhu své dráhy; po dojezdu se okamžitě odešle přesný konečný čas a druhá dráha může pokračovat. Průběžné odesílání je ve výchozím nastavení vypnuté.

Nastavení se ukládá do uživatelského souboru `.playoff_settings.json` i do uloženého projektu `.setup`.

## Maticové panely MAX7219

V dialogu `Nastavení → USB spojení a panely` má každý panel vlastní volbu obsahu pro režim `PLAYOFF` i `LAPS`. Přepnutí režimu ihned odešle nově zvolený obsah na všechny připojené panely. U maticových panelů ID-3 a ID-4 lze navíc zvolit `Odpočet + stopky A` nebo `Odpočet + stopky B`; na dvanáctimodulovém panelu je odpočet vlevo a čas příslušné dráhy vpravo.

Každý panel ID-1 až ID-4 má v témže dialogu samostatnou volbu `Posun (ms)` pro vlastní rolování a animace firmware. Rychlost propagačního textu se nastavuje nezávisle. Po skončení PROMO aplikace obnoví uloženou rychlost každého panelu, takže PROMO ani přepnutí režimu nezpomalí jméno soutěžícího na maticovém panelu.

Firmware maticového panelu vyhrazuje horní řádek pro české háčky a čárky a znaky kreslí o řádek níže. Při volbě statického týmu se akcent rolovaného jména nepřekryje přes pevný název týmu vlevo.

## Propagační text na LED displejích

Položka „Nastavit propagační text“ v nabídce Nastavení uloží text o délce nejvýše 79 základních znaků bez diakritiky. Tlačítko `PROMO` v horní liště odešle text na všechny nastavené LED displeje, pokud právě neběží závod, odpočet ani měření času.

K dispozici je plynulá rotace řízená aplikací, která funguje i s firmwarem displeje 1.0, nativní rolování panelu příkazem `SCR` a statický text příkazem `TXT`. Posuvník nastavuje rychlost od 1 do 20 znaků za sekundu; text, režim i rychlost se ukládají do uživatelského JSON i do souboru projektu. START nebo potvrzená změna režimu PLAYOFF/LAPS propagační text smaže a vrátí běžné chování displejů.

## Inicializace USB zařízení

Okno **Nastavení → Debug** zobrazuje COM porty, stav GATE a panelů ID-1 až ID-4, chyby, fronty a historii událostí. Příkaz **Ověřit USB (PING)** zaznamená odpovědi připojených zařízení. Každá brána a panel mají samostatný reset a u všech čtyř panelů lze nastavit čas čekání na odpověď.

Brána a oba LED displeje se připojují nezávisle. Pro každé zařízení lze zvolit „Nepoužívat“, takže je možné provozovat nebo testovat samotný LED displej bez připojené brány. Aplikace odmítne přiřazení stejného COM portu více zařízením a zobrazí srozumitelnou chybu.

Pravá část dialogu USB nastavení zobrazuje nalezenou bránu a LED displeje podle uloženého přiřazení a dostupných informací zařízení. Dočasně nedostupný nebo právě se probouzející displej neblokuje druhý displej a při dalším odeslání se zkusí znovu. Potvrzení změny nastavení zachová nezměněné spojení displeje a bránu podle potřeby odpojí nebo znovu připojí, takže není nutné odpojovat USB ani restartovat aplikaci.

## Aktualizace programu

Po potvrzení nové verze se otevře samostatné okno „Aktualizace Playoff“. Zobrazuje připojení k serveru, průběh a velikost stahovaného instalačního souboru, jeho ověření a spuštění instalátoru.

Okno updateru používá ikonu `playoff.ico` stejně jako hlavní aplikace a ostatní dialogy.

Instalátor se před spuštěním kontroluje podle velikosti a SHA-256 uvedeného v aktualizačním manifestu. Při chybě zůstane okno otevřené se srozumitelnou zprávou a technickými podrobnostmi; uživatel může stahování zopakovat, zavřít updater nebo znovu spustit původní Playoff.

Aplikace nabídne instalaci pouze tehdy, když je číslo zveřejněné verze skutečně vyšší než číslo právě spuštěné verze; starší vydání proto nelze omylem nabídnout jako aktualizaci.

---

# Hardware (Arduino MEGA)

Projekt používá dva nezávislé semafory, dvě laserové brány a komunikaci RS485.

## Pinout

### Semafor A

| Pin | Funkce |
|------|---------|
| D9 | Red 1 |
| D10 | Red 2 |
| D11 | Green |
| D12 | Piezo A |
| D22 | Laserová brána A |
| D25 | WS2812B A (16 LED) |

### Semafor B

| Pin | Funkce |
|------|---------|
| D3 | Red 1 |
| D5 | Red 2 |
| D6 | Green |
| D4 | Piezo B |
| D24 | Laserová brána B |
| D23 | WS2812B B (16 LED) |

### Ostatní

| Pin | Funkce |
|------|---------|
| D8 | START tlačítko |
| D2 | RS485 EN |
| D26 | Piezo SUM |
| RX0/TX0 | USB |
| RX1/TX1 | RS485 |

---

# WS2812B LED pásky

Každý semafor používá samostatný pásek 16 LED.

- LED 0–7 = RED1
- LED 8–15 = RED2
- GREEN = všech 16 LED zeleně

Používá se plynulý náběh a doběh (fade in / fade out) stejně jako u klasických LED výstupů.

---

# Komunikace

## PC → Arduino

```text
start
```

## Arduino → PC

```text
ok
finish_a
finish_b
race_finished
```

---

# False Start

Během odpočtu je sledována laserová brána.

Pokud jezdec vyjede předčasně:

- vyhlásí se FALSE START
- spustí se světelná a zvuková signalizace
- návrat vozidla na start se ignoruje

Vyhodnocení cíle:

### Bez false startu

1. průjezd = odjezd ze startu
2. průjezd = cíl

### Po false startu

1. průjezd = false start
2. průjezd = návrat na start
3. průjezd = cíl

---

# Firmware Brána (semafor mega)

### FW 1.0
- jeden semafor

### FW 1.1
- dva semafory
- dvě laserové brány

### FW 1.2
- odesílání průjezdů do aplikace

### FW 1.3
- RGB WS2812B pásky
- opravy false start logiky

### FW 1.4
- dva RGB pásky (16 LED + 16 LED) https://www.laskakit.cz/8x-inteligentni-rgb-led-neopixel-pasek--ws2812b--5050--5v/
- piezo SUM
- ochrana proti držení START tlačítka
- rozšířená false start logika
- stabilnější měření kol
- debounce průjezdu bránou

### FW 1.5
- režim brány (playoff/laps) příkazy: mode_playoff a mode_laps

# Firmware 7 segmentový displej (nano)

### FW 1.0
- 7 segmentový LED displej ovládaný Arduino Nano, připojený segmenty přes posuvné registry 74HC

### FW 1.1
- plynulá kruhová rotace textu bez prázdného restartu
- zachování mezer v propagačním textu
- ovládání rychlosti příkazem `SPD`

---

# 3D tisk

Semafory se skládají z:

- základny s elektronikou
- základny bez elektroniky
- držáků světel
- průhledných světelných prstenců

Modely jsou připraveny pro 3D tisk.

---

# ROBO 2026

Ukázka použití ze soutěže ROBO 2026 – Techmania a SOUE Plzeň

[![](https://github.com/pihrt-com/playoff/blob/main/Example/fin1.jpg?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/jpg1.png)

[![](https://github.com/pihrt-com/playoff/blob/main/Example/fin2.jpg?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/jpg2.png)

[![](https://github.com/pihrt-com/playoff/blob/main/Example/fin3.jpg?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/jpg3.png)

[![](https://github.com/pihrt-com/playoff/blob/main/Example/fin4.jpg?raw=true)](https://github.com/pihrt-com/playoff/blob/main/Example/jpg4.png)

| | | |
|---|---|---|
| [![ROBO 2026 – 20261104_075313](Foto/20261104_075313.jpg)](Foto/20261104_075313.jpg) | [![ROBO 2026 – 20261104_075342](Foto/20261104_075342.jpg)](Foto/20261104_075342.jpg) | [![ROBO 2026 – 20261104_075349](Foto/20261104_075349.jpg)](Foto/20261104_075349.jpg) |
| [![ROBO 2026 – 20261104_075437](Foto/20261104_075437.jpg)](Foto/20261104_075437.jpg) | [![ROBO 2026 – 20261104_080151](Foto/20261104_080151.jpg)](Foto/20261104_080151.jpg) | [![ROBO 2026 – 20261104_080201](Foto/20261104_080201.jpg)](Foto/20261104_080201.jpg) |
| [![ROBO 2026 – 20261104_080219](Foto/20261104_080219.jpg)](Foto/20261104_080219.jpg) | [![ROBO 2026 – 20261104_080224](Foto/20261104_080224.jpg)](Foto/20261104_080224.jpg) | [![ROBO 2026 – 20261104_113614](Foto/20261104_113614.jpg)](Foto/20261104_113614.jpg) |

---

# Kredity

- Arduino MEGA
- Python
- Tkinter
- Adafruit NeoPixel
- Martin Pihrt (APP, FW)
- David Netušil (HW, 3D)

---

# Printables

https://www.printables.com/model/1658726-playoff-semaphore-for-robocompetition

# PIHRT.COM

https://pihrt.com/elektronika/493-playoff-app-pro-robovehicle
