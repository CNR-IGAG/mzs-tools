About
"""""

Credits
=======

**Contributors**

* Giuseppe Cosentino (CNR-GEO)
* Francesco Pennica (CNR-GEO)
* Emanuele Tarquini (v1.x)

**Special Thanks**

* Francesco Stigliano (MS projects support)
* Monia Coltella (MS standard support)
* Alessandro Pasotti (QGIS 3 port, v1.5)

**License**

This project is licensed under the **GPL-3.0 License**.

**Acknowledgements**

* Additional tools and libraries:
    * `QGIS Plugin Templater <https://gitlab.com/Oslandia/qgis/template-qgis-plugin>`_
    * `qgis-plugin-ci <https://github.com/opengisch/qgis-plugin-ci>`_
    * `pytest-qgis <https://github.com/osgeosuomi/pytest-qgis>`_
    * `UCanAccess <https://github.com/spannm/ucanaccess>`_ (Apache-2.0 license)
    * `JayDeBeApi <https://github.com/baztian/jaydebeapi>`_ (LGPL-3.0 license)
* MS3 survey planning (control points) implements the algorithms of Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E., Ortolano, G., & Catalano, S. (2026). *Python modules for GIS-based planning of Level 3 Seismic Microzonation investigation campaigns* (Version 1.0.0). Zenodo. `doi:10.5281/zenodo.18214590 <https://doi.org/10.5281/zenodo.18214590>`_ - CC BY 4.0 license; integrated in MzS Tools by G. Cosentino and F. Pennica
* 'CNR' logo, 'IGAG' logo, 'LabGIS' logo, 'DPC' logo, 'Conferenza regioni e provincie autonome' logo and 'Regioni' logos belong to their respective owners who retain all rights in law;
* Italian administrative boundaries data by `Istituto Nazionale di Statistica (ISTAT) <https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/>`_ - CC BY 4.0 Deed;

Licenza
=======

Codice del Plugin
-----------------

Il plugin **MzS Tools** è rilasciato sotto la **GNU General Public License v3.0 o successiva (GPLv3)**.

Il testo completo della licenza è disponibile nel file `LICENSE
<https://github.com/CNR-IGAG/mzs-tools/blob/master/LICENSE>`_ del repository.

Documentazione
--------------

Questa documentazione è rilasciata con licenza `Creative Commons Attribution 4.0 International License (CC BY 4.0) <https://creativecommons.org/licenses/by/4.0/>`_.

.. image:: https://licensebuttons.net/l/by/4.0/88x31.png
   :target: https://creativecommons.org/licenses/by/4.0/
   :alt: CC BY 4.0

Per maggiori informazioni sulla CC BY 4.0, visita: `<https://creativecommons.org/licenses/by/4.0/>`_.

Changelog
=========

v2.1.1-beta1
    - Aggiunto lo strumento e algoritmo di processing "Pianificazione indagini MS3": pianificazione delle campagne di
      indagine per la Microzonazione Sismica di Livello 3 con l'approccio dei Punti di Controllo (Porchia et al.,
      2026), con reti di Punti di Controllo, associazione delle indagini esistenti, sintesi per zona, risultati in un
      GeoPackage con stili e report HTML
    - Toolbar riorganizzata: importazione, esportazione, cruscotto dati delle indagini, report indagini e pianificazione
      indagini MS3 sono ora nel nuovo menu "Gestione dati"
    - Rimosso lo strumento di controllo dell'integrità del progetto: i controlli vengono eseguiti automaticamente
      all'apertura del progetto e dal cruscotto del progetto

v2.1.0
    - Aggiornati i gruppi di layout "Carta di microzonazione sismica (FA)" e "Carta delle indagini"
    - Aggiunto un nuovo provider di processing con i primi algoritmi per la gestione dei progetti e l'elaborazione dei
      dati (utilizzabili anche in modalità batch e con ``qgis_process``):

      - "Aggiorna progetto MzS Tools" e "Aggiorna i progetti MzS Tools di una cartella", per aggiornare i progetti
        >= 2.0.0 senza aprirli
      - "Crea progetto MzS Tools da progetto standard" e "Crea progetti MzS Tools dai progetti standard di una
        cartella", per creare nuovi progetti e importare tutti i dati dei progetti standard senza aprirli
      - "Esporta progetto MzS Tools in progetto standard" e "Esporta i progetti MzS Tools di una cartella in progetti
        standard", per esportare i progetti nella struttura standard MS senza aprirli
      - "Pulizia topologica dei poligoni", per rimuovere sovrapposizioni e duplicati, assorbire i poligoni piccoli,
        riempire i piccoli vuoti e applicare facoltativamente una semplificazione che preserva la topologia all'interno
        di un singolo layer poligonale o tra layer diversi; disponibile anche come strumento del plugin (menu dei
        layer) per rimuovere sovrapposizioni e duplicati all'interno dei layer Stab, Instab o Geotec e tra i layer Stab
        e Instab, con anteprima delle modifiche, backup automatico del database e ripristino delle tabelle ripulite da
        un backup

    - Aggiunto il pannello sperimentale "Cruscotto dati delle indagini" per consultare e modificare siti puntuali e
      lineari, indagini, parametri, curve e dati HVSR in un unico albero sincronizzato con la selezione sulla mappa, con:

      - log grafici delle indagini (colonna litologica con i colori della CGT, falda, profili numerici in profondità,
        granulometria di laboratorio), esportabili in PNG o SVG
      - controlli di coerenza sugli strati litologici e sugli allegati, mostrati sulle indagini e (su richiesta) sui siti
      - validazione dei dati prima del salvataggio, creazione di nuovi siti sulla mappa, gestione dei file allegati

    - Aggiunto il pannello sperimentale "Cruscotto del progetto" che riassume lo stato dello studio, con:

      - dati principali, grafici sulle indagini e sulla zonazione, avanzamento degli elaborati con i dati mancanti e i
        controlli non superati, stato del progetto e metadati dello studio
      - controlli di conformità agli Standard MS 4.2 su indagini, CGT, zonazione e metadati, e controlli geometrici
        eseguiti in background, con un punteggio di conformità e gli elementi non conformi mostrati sulla mappa
      - esportazione di un report HTML

    - Aggiunto lo strumento e algoritmo di processing "Report indagini": report HTML delle indagini di un tipo_ind con
      tabelle filtrabili, grafici, colonne stratigrafiche identiche, un solo SMS per Tipo_z, parametri per strato,
      profili di Vs con Vs,eq e categoria di sottosuolo NTC 2018, e disegni PDF/PNG delle colonne stratigrafiche SMS
    - Aggiunto lo strumento sperimentale "Unisci progetti MzS Tools" per creare un progetto multi-comunale a partire da
      progetti esistenti
    - I layer di editing vengono ora caricati con il provider OGR invece del provider SpatiaLite, per evitare problemi
      di blocco del database (`QGIS #68414 <https://github.com/qgis/QGIS/issues/68414>`_)
    - Numerose correzioni e miglioramenti in tutte le funzioni del plugin

v2.0.8
    - Sistemato un problema con l'eliminazione di un'indagine quando sono presenti dati estesi HVSR correlati
    - Gruppo dei layout 'Carta delle indagini' aggiornato
    - Aggiunto un nuovo gruppo di layout 'Carta di microzonazione sismica (FA)' e relativo layout di stampa
    - Refactor del codice di migrazione del progetto e aggiunta di un changelog più dettagliato
    - Blocco della duplicazione dei layer gestiti dal plugin
    - Decoupling della gestione delle attività di importazione/esportazione dei dati dalla GUI
    - Correzioni e strumenti per i nuovi requisiti di sicurezza del repository dei plugin QGIS

v2.0.7
    - Sistemato un problema con la visualizzazione delle indagini
    - Miglioramenti nella gestione dei test automatici
    - Risolto un problema con l'uso di QMetaType/QVariant nel processo di esportazione per QGIS < 3.38
    - Risolto un problema con l'uso di Path.walk() nel processo di importazione per Python < 3.12
    - Aggiornata la versione minima di QGIS a 3.34

v2.0.6
    - Correzione per i campi interi convertiti in float negli shapefile esportati
    - Aggiornati i layer per i layout di stampa
    - Ristrutturazione dei test automatici

v2.0.5
    - Corretta la vista HVSR per gestire il caso di utilizzo della virgola come separatore decimale nel campo testuale "valore"
    - Nuovo strumento per controllare ed installare le librerie python richieste (in alternativa a QPIP) e rilevare
      l'installazione di Java
    - Nuova impostazione per memorizzare manualmente il percorso della Java JRE
    - Disabilitata la dipendenza del plugin da QPIP
    - Miglioramenti nella gestione del database
    - Miglioramenti nell'importazione ed esportazione dei dati

v2.0.4
    - Aggiornati alcuni layer e simbologie per i layout di stampa
    - Aggiornamento degli strumenti di sviluppo
    - Aggiornamenti per la compatibilità con PyQt6 (sperimentale)

v2.0.3
    - Sistemata la vista HVSR per i progetti creati con la versione 2.0.2, per i quali il template di database non
      includeva il cambiamento

v2.0.2
    - Risolti alcuni problemi di lentezza nel caricamento del progetto e di uso eccessivo di memoria causati
      dall'inserimento di un'immagine con risoluzione troppo elevata nei layout di stampa.
    - Aggiornata la vista dei valori HVSR in modo da includere i valori inseriti nella tabella non standard dedicata.
    - Corretto un simbolo SVG nella Carta Geologico-Tecnica e Carta delle MOPS

v2.0.1
    - Risoluzione di bug minori
    - Aggiornata la logica per la mappa HVSR tramite la creazione di una vista dedicata nel database

v2.0.0
    - Rinnovo generale del plugin
    - Miglioramento della gestione dei progetti e dei database
    - Accesso diretto e cross-platform ai database Microsoft Access ("CdI_Tabelle.mdb") per l'importazione ed
      esportazione dei dati (richiede l'installazione di Java JVM 64 bit e di librerie esterne gestite tramite il plugin
      per QGIS "QPIP")
    - Compatibilità preliminare con PyQt6

v1.9.4
    - Sistemati i layer per i layout di stampa

v1.9.3
    - Hotfix per la disconnessione dei segnali di editing
    - Sistemati i trigger delle tabelle stab, instab, isosub

v1.9.2
    - Introdotti alcuni elementi di compatibilità con le future versioni degli Standard MS
    - Unificati i layer "Zone stabili" e "Zone instabili" dei livelli 2-3, così come previsto dagli Standard MS
    - Nel progetto QGIS i layer gestiti dal plugin sono ora impostati come "richiesti", ed i layer per i layout di
      stampa sono impostati in sola lettura; l'utente viene avvisato nel caso in cui tenti di rinominare un layer
      richiesto
    - Semplificato e reso più efficiente lo strumento di creazione di un nuovo progetto
    - Aggiunto uno strumento per l'inserimento e la modifica dei metadati dello studio di MS
    - Sistemata e resa automatica l'impostazione dei controlli di editing topologico e sovrapposizione fra determinati
      layer, quali "Zone stabili" e "Zone instabili"
    - Aggiunto uno strumento di configurazione del plugin in cui è possibile attivare o disattivare l'impostazione
      automatica dei controlli di editing topologico e sovrapposizione fra i layer
    - Rimossi gli strumenti di editing dalla toolbar di MzS Tools (le impostazioni di editing topologico sono ora
      gestite automaticamente tramite gli strumenti di editing base di QGIS)
    - Rimosso lo strumento di copia delle feature fra i layer "Zone stabili" e "Zone instabili"
    - Risolti alcuni problemi con l'importazione e l'esportazione dei dati
    - Risolti diversi problemi minori

v1.9.1
    - Updated style expressions for MS level 2-3 layers

v1.9.0
    - Updated styles and print layouts
    - Improved compatibility with MS standard v4.2

v1.8.3
    - Updated styles and expressions in QGIS project
    - Updated and improved print layouts
    - Added available regional CTR WMS services
    - Fix potential problems in import process

v1.8.2
    - Experimental fixes for slow data import and export processes
    - Updated styles and expressions in QGIS project
    - Updated and improved print layouts

v1.8.1
    - Fix problem with version strings in project update

v1.8
    - QGIS project template improvements

v1.7
    - Update ISTAT administrative boundaries and codes to the `latest 2022 version <https://www.istat.it/it/archivio/222527>`_
    - Update styles for editing layers
    - Add QGIS action for punctual and linear surveys layers to directly search for available survey documents in the project folder

v1.6
    - Fix Python error in geotec editing
    - Update project template (snapping options, symbols)

v1.5
    - Ported to QGIS v3

v1.4
    -  Updated to new MS 4.2 standards;
    -  update project (fixed labels, update .py files, added new style);
    -  updated italian manual.

v1.3
    -  updated layout "CDI - Carta delle Indagini" (added legend);
    -  updated export shapefiles and "Export geodatabase to project folder" tool (to meet the standards);
    -  removed "Validate project" tool;
    -  fixed bug in log files;
    -  update project (fixed labels, update .py files);
    -  updated italian manual.

v1.2
    -  updated layouts ("Carta di Microzonazione Sismica (FA 0.1-0.5 s)", "Carta di Microzonazione Sismica (FA 0.4-0.8 s)", "Carta di Microzonazione Sismica (FA 0.7-1.1 s)");
    -  added "pkey" field in "Indagini" and "Parametri" tables;
    -  removed english manual.

v1.1
    -  modified the layout layer "CDI - Indagini puntuali";
    -  modified the layout layer "MOPS - HVSR";
    -  updated export database ("CdI_Tabelle.sqlite").

v1.0
    -  stable version;
    -  added a new video-guide ("Indagine stazione singola (HVSR)");
    -  update project (fixed labels and styles errors, update .py files);
    -  updated italian manuals.

v0.9
    -  update table "Indagine stazione singola (HVSR)", "freq.ui" mask and added a new layout ("Carta delle frequenze naturali dei terreni fr");
    -  update constraint "quota_slm_top_verify" and "quota_slm_bot_verify" in "indagini_puntuali", "parametri_puntuali" and "parametri_lineari" tables;
    -  moved export process to a separate thread;
    -  export progress shown in qgis interface;
    -  fixed bug in "siti_ind_param.py";
    -  update "New project" tool;
    -  added a new table ("metadati");
    -  added a new video-guide ("Indagine stazione singola (HVSR)");
    -  update project (in particular .ui, .py files);
    -  updated italian manuals.

v0.8
    -  fixed bug in "indagini_puntuali.py";
    -  update "siti_puntuali" and "siti_lineari" triggers;
    -  added a new table ("Indagine stazione singola (HVSR)") and a new layout ("Carta delle frequenze naturali dei terreni");
    -  update project (in particular .ui, .py files);
    -  changed update project process and removed "Update project" tool;
    -  updated italian manuals.

v0.7
    -  moved import process to a separate thread;
    -  import progress shown in qgis interface;
    -  fixed bug with empty numeric values in csv files during import;
    -  reimplemented import log file;
    -  added "Update project" tool;
    -  update project (in particular .ui, .py files);
    -  updated italian manuals.

v0.6
    -  video-guide additions;
    -  update project (in particular .ui, .py files);
    -  resolved bugs;
    -  updated italian manual.

v0.5
    -  improved "Add feature or record" tool;
    -  removed useless tool;
    -  update project (in particular .ui, .py files);
    -  resolved bugs;
    -  updated manuals.

v0.4
    -  initial relase.
