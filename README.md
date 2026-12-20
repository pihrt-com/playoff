# Playoff

[![Stable release](https://img.shields.io/github/v/release/pihrt-com/playoff?display_name=tag&sort=semver&label=stable)](https://github.com/pihrt-com/playoff/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/pihrt-com/playoff/total?label=downloads&logo=github)](https://github.com/pihrt-com/playoff/releases)
[![Tests](https://img.shields.io/github/actions/workflow/status/pihrt-com/playoff/tests.yml?branch=main&event=push&label=tests&logo=githubactions)](https://github.com/pihrt-com/playoff/actions/workflows/tests.yml?query=branch%3Amain)
[![License](https://img.shields.io/github/license/pihrt-com/playoff?label=license)](https://github.com/pihrt-com/playoff/blob/main/LICENSE)

Zde naleznete aplikaci pro MS Windows (instalace i portable verze), dokumentaci hardware (zapojení, 3D modely, STL soubory) a firmware pro Arduino.

V aplikaci lze generovat pavouka až pro 28 týmů. Levým tlačítkem zadáváme číslo nebo název týmu, pravým tlačítkem postupujeme tým do dalšího kola. Výsledný pavouk lze uložit, načíst, exportovat do PDF a propojit se startovními semafory. Nebo se lze přepnout do řežimu měření časů jednotlivých kol.

Import pro předkolo používá výsledky soutěžního systému [ROBO](https://github.com/pihrt-com/robo).

Uživatelské rozhraní lze v nabídce Nastavení přepnout mezi češtinou, slovenštinou, angličtinou a němčinou.

Podrobný návod k instalaci, režimům PLAYOFF a LAPS, týmům a ROBO, USB panelům, zvukům, diagnostice, aktualizacím a hardware je dostupný česky i anglicky v [GitHub Wiki](https://github.com/pihrt-com/playoff/wiki).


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


## Průběžný čas na LED displejích

V nabídce Nastavení lze volbou „Měřit a zobrazit čas kola“ zapnout měření drah A a B. Zatržítko „Odesílat na LED průběžný čas“ navíc zapne pravidelné odesílání běžícího času na příslušný LED displej. Položka „Rychlost obnovování“ nabízí intervaly od 0,1 s do 1,0 s. Každý displej se aktualizuje jen po dobu běhu své dráhy; po dojezdu se okamžitě odešle přesný konečný čas a druhá dráha může pokračovat. Průběžné odesílání je ve výchozím nastavení vypnuté.

## Maticové LED displeje s MAX7219

V dialogu `Nastavení → USB spojení a panely` má každý panel vlastní volbu obsahu pro režim `PLAYOFF` i `LAPS`. Přepnutí režimu ihned odešle nově zvolený obsah na všechny připojené panely. U maticových panelů ID-3 a ID-4 lze navíc zvolit `Odpočet + stopky A` nebo `Odpočet + stopky B`. Na dvanáctimodulovém panelu je odpočet vlevo a čas příslušné dráhy vpravo. Každý panel ID-1 až ID-4 má v témže dialogu samostatnou volbu `Posun (ms)` pro vlastní rolování a animace firmware. Rychlost propagačního textu se nastavuje nezávisle.

## Propagační PROMO text na displejích

Položka „Nastavit propagační text“ v nabídce Nastavení uloží text o délce nejvýše 79 základních znaků bez diakritiky. Tlačítko `PROMO` v horní liště odešle text na všechny nastavené LED displeje, pokud právě neběží závod, odpočet ani měření času.

## Aktualizace programu

Po potvrzení nové verze se otevře samostatné okno „Aktualizace Playoff“. Zobrazuje připojení k serveru, průběh a velikost stahovaného instalačního souboru, jeho ověření a spuštění instalátoru. Instalátor před spuštěním kontroluje velikosti a SHA-256 uvedené v aktualizačním manifestu. Při chybě zůstane okno otevřené se srozumitelnou zprávou a technickými podrobnostmi. Uživatel může stahování zopakovat, zavřít updater nebo znovu spustit původní Playoff.

## ROBO 2026

Ukázka použití ze soutěže ROBO 2026 – Techmania Plzeň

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

## Printables
https://www.printables.com/model/1658726-playoff-semaphore-for-robocompetition

## PIHRT.COM
https://pihrt.com/clanky/playoff-app-pro-robovehicle

> [!VAROVÁNÍ]
> **Aktuální verze nejsou opatřeny digitálním podpisem kódu.** Systém Windows SmartScreen proto může u přenositelného (portable) souboru i u instalátoru zobrazit varování. Soubory stahujte výhradně ze sekce [GitHub Releases](https://github.com/pihrt-com/playoff/releases) v tomto repozitáři, ověřte zveřejněný kontrolní součet SHA-256 a program spusťte pouze v případě, že dané verzi důvěřujete. K úplnému vyřešení tohoto problému je zapotřebí certifikát pro podepisování kódu od důvěryhodné autority. I v případě, že je vydavatel nově podepsán, může trvat určitou dobu, než si v systému SmartScreen vybuduje reputaci.

> [!WARNING]
> **Current releases are not code-signed.** Windows SmartScreen may therefore display a warning for both the portable and the installer. Download only from this repository's [GitHub Releases](https://github.com/pihrt-com/playoff/releases), verify the published SHA-256 checksum, and run it only if you trust that release. A publicly trusted code-signing certificate is required to resolve this properly. Even a newly signed publisher can need time to establish SmartScreen reputation.
