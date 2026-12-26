<img src="aikiword.svg" width="96" align="right" alt="Icona di AIKIWORD">

# AIKIWORD

Un editor di testo leggero e minimalista per Ubuntu, in stile WordPad.
È un solo file Python che usa GTK 4 e libadwaita, senza altre dipendenze.

![AIKIWORD con un documento aperto](schermata.png)

## Cosa fa

- Apre e salva **RTF** e **testo semplice**, esporta in **PDF** e stampa
- Carattere, dimensione, grassetto, corsivo, sottolineato, barrato, colore, evidenziatore, apice e pedice
- Allineamento, rientri, interlinea, elenchi puntati e numerati
- Annulla/ripeti, trova e sostituisci, zoom, righello in centimetri, conteggio parole
- Avvisa prima di perdere modifiche, formattazione o contenuti che non sa gestire

## Installazione

Provato su Ubuntu 26.04. Servono GTK 4 e libadwaita 1.7 o successiva:

```bash
sudo apt install git python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

Poi scarica e installa (solo per il tuo utente, senza `sudo`):

```bash
git clone https://github.com/plotter-penguin/aikiword.git
cd aikiword
sh installa.sh
```

Per toglierlo: `sh installa.sh --rimuovi`

Si può anche avviare senza installarlo: `python3 aikiword.py documento.rtf`

## Limiti

- Non apre DOCX e ODT: vanno prima salvati come RTF
- Non mostra immagini, tabelle e intestazioni dei file RTF

## Scorciatoie

| Tasti | Azione |
| --- | --- |
| Ctrl+B / I / U | Grassetto, corsivo, sottolineato |
| Ctrl+L / E / R / J | Sinistra, centro, destra, giustificato |
| Ctrl+Maiusc+L | Elenco puntato |
| Ctrl+F | Trova e sostituisci |
| Ctrl+Maiusc+V | Incolla senza formato |
| Ctrl + / − / 0 | Zoom |

## Test

```bash
python3 test_aikiword.py
```

## Licenza

[MIT](LICENSE)
