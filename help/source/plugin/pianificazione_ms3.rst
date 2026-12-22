.. _pianificazione-ms3:

Pianificazione indagini MS3
---------------------------

.. |ico_ms3_planning| image:: ../img/ico_ms3_planning.png
  :height: 25

Lo strumento |ico_ms3_planning| **Pianificazione indagini MS3**, nel menu *Gestione dati* della toolbar di MzS Tools
(disponibile anche nel menu del plugin), analizza le indagini già presenti nel database del progetto e indica **dove
mancano dati** per lo studio di Microzonazione Sismica di **Livello 3**. Usa un approccio a **Punti di Controllo**
(PC): punti distribuiti regolarmente sull'area di studio, ai quali vengono associate le indagini vicine, dello stesso
tipo di zona e di qualità sufficiente:

- **PC Tipo 1**: maglia ampia (predefinita 1000 m), con le indagini per il modello di sottosuolo (sondaggi,
  Down-Hole, MASW...);
- **PC Tipo 2**: maglia fitta (predefinita 500 m), con le misure HVSR per le variazioni laterali;
- **PC Tipo 3**: un punto in ogni zona che non contiene PC di maglia, per garantirne una rappresentanza minima.

Il risultato è un **GeoPackage** con i layer di lavoro, i conteggi per PC e per zona e gli stili già pronti, e un
**report HTML** con tabelle, grafici e mappe. I PC senza indagini e le zone con conteggio zero sono le **lacune** su
cui recuperare dati pregressi o programmare nuove indagini.

Lo strumento è disponibile solo con un progetto MzS Tools aperto e aggiornato alla versione corrente del plugin. Il
database delle indagini viene soltanto letto: lo strumento non lo modifica.

.. Note:: Lo strumento implementa gli algoritmi pubblicati da Porchia et al. (2026): chi utilizza i risultati è
   invitato a citare la pubblicazione (vedi: `Citazione`_).

.. Note:: Lo strumento è disponibile anche come algoritmo di Processing, utilizzabile senza aprire il progetto in QGIS
   (vedi: :ref:`processing-pianificazione-ms3`).

Dati di partenza
""""""""""""""""

Dal database ``indagini.sqlite`` lo strumento legge:

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Tabelle
     - Utilizzo
   * - ``sito_puntuale``, ``sito_lineare``
     - geometria delle indagini (collegamento con ``id_spu`` / ``id_sln``)
   * - ``indagini_puntuali``, ``indagini_lineari``
     - tipo (``tipo_ind``) e identificativo di ogni indagine
   * - ``parametri_puntuali``, ``parametri_lineari``
     - qualità (``attend_mis``: 1 Alta, 2 Media, 3 Bassa); vale la classe peggiore tra i parametri dell'indagine
   * - ``stab_l1``, ``instab_l1`` (oppure ``stab_l23``, ``instab_l23``)
     - zone stabili (``Tipo_z``) e instabili (``Tipo_i``)
   * - ``comune_progetto``, ``mzs_tools_version``, ``tbl_tipo_ind_p``, ``tbl_tipo_ind_l``
     - nome del comune, versione del database, descrizioni dei tipi di indagine

L'**Area di studio MS3** non è nel database: è un **layer poligonale** esterno (shapefile, GeoPackage o layer del
progetto), che può avere un sistema di riferimento diverso da quello del database ed è riproiettato al volo. Se il
layer si chiama *Area di studio MS3* viene proposto in automatico.

I passi di griglia e i raggi sono espressi in metri: il database deve essere in un **sistema di riferimento
proiettato** (ad esempio EPSG:32633 o EPSG:6707).

Avvio dello strumento
"""""""""""""""""""""

Aprire il progetto MzS Tools, caricare il layer dell'area di studio MS3 e avviare lo strumento dal menu *Gestione dati*
della toolbar. La finestra, non modale, è organizzata in schede da compilare da sinistra a destra; il pulsante
**Esegui** avvia l'elaborazione. In ogni scheda una figura esplicativa mostra l'effetto delle impostazioni e alcune figure si aggiornano
mentre si modificano i valori.

In basso sono sempre disponibili i pulsanti **Carica parametri...** e **Salva parametri...** (file JSON, utile per
ripetere la stessa elaborazione) e **Ripristina predefiniti**.

Scheda 1 · Dati
~~~~~~~~~~~~~~~

.. image:: ../img/pianificazione_ms3_dati.png
  :width: 700
  :align: center

Riporta il contenuto del database (comune, versione, sistema di riferimento, numero di siti, indagini e zone) e
permette di scegliere:

- l'**Area di studio MS3**: il layer poligonale esterno (o un file da aprire con **Apri file...**); sotto il campo
  compaiono la superficie e quanti siti puntuali e lineari ricadono nell'area;
- le **zone da usare**: Livello 1 (``stab_l1`` / ``instab_l1``) oppure Livello 2-3 (``stab_l23`` / ``instab_l23``).

Gli **avvisi** segnalano i problemi trovati nei dati: indagini senza ``attend_mis``, indagini senza sito, assenza di
zone instabili.

Scheda 2 · Punti di Controllo
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. image:: ../img/pianificazione_ms3_pc.png
  :width: 700
  :align: center

.. list-table::
   :header-rows: 1
   :widths: 35 15 50

   * - Parametro
     - Predefinito
     - Significato
   * - Passo PC Tipo 1
     - 1000 m
     - lato della cella della maglia ampia
   * - Passo PC Tipo 2
     - 500 m
     - lato della cella della maglia fitta
   * - Costruisci i PC anche nelle zone instabili
     - no
     - se attivo, i PC in zona instabile restano e ricevono ``Tipo_i``; i PC Tipo 3 coprono anche le zone instabili
   * - Aggiungi un PC Tipo 3
     - sì
     - un punto interno (*pointOnSurface*) in ogni poligono di zona senza PC di maglia

Il numero di *PC di maglia stimati* è un conteggio orientativo (superficie / passo²). Aree piccole o molto
eterogenee richiedono maglie più fitte; aree estese e omogenee si rappresentano con maglie più larghe.

Scheda 3 · Tipi di indagine
~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. image:: ../img/pianificazione_ms3_tipi.png
  :width: 700
  :align: center

La tabella elenca i tipi presenti nel database, con descrizione, famiglia (P puntuale, L lineare), numero e
distribuzione della qualità. Le colonne **PC 1** e **PC 2** stabiliscono a quale famiglia di PC associare ciascun tipo:
un tipo non selezionato non viene considerato. La cella *n.d.* evidenziata segnala indagini senza ``attend_mis``.

Il pulsante dei valori predefiniti ripristina: PC 1 = ``S``, ``SS``, ``SC``, ``DH``, ``MASW``; PC 2 = ``HVSR``. È
possibile mostrare anche i tipi dello Standard MS non presenti nel database.

Scheda 4 · Criteri
~~~~~~~~~~~~~~~~~~

.. image:: ../img/pianificazione_ms3_criteri.png
  :width: 700
  :align: center

.. list-table::
   :header-rows: 1
   :widths: 35 20 45

   * - Parametro
     - Predefinito
     - Significato
   * - Usa solo le indagini con qualità almeno
     - sì, 1 - Alta
     - scarta le indagini di qualità peggiore
   * - Indagini senza ``attend_mis``
     - qualità Bassa (3)
     - come trattarle: Bassa, Media, Alta o sempre escluse
   * - Raggio
     - metà diagonale
     - distanza massima PC-indagine: metà diagonale (lato × √2 / 2) o metà lato della cella
   * - Tolleranza
     - 1,05
     - moltiplicatore del raggio (1,05 = +5%)
   * - Considera anche le indagini in zone instabili
     - no
     - se disattivo, le indagini con ``Zona_Lv1`` = ``INSTAB`` sono escluse

Il raggio effettivo è mostrato sotto i parametri (con i valori predefiniti: 742 m per il Tipo 1 e 371 m per il
Tipo 2). Un'indagine è associata a un PC solo se ricade nello stesso tipo di zona: stesso ``Tipo_z`` per i PC in MOPS,
stesso ``Tipo_i`` per i PC in zona instabile; i PC fuori da ogni zona non hanno vincoli. La figura mostra cinque
indagini di esempio attorno a un PC.

.. Note:: Se molte indagini non hanno ``attend_mis`` (ad esempio le sismiche a rifrazione), con le impostazioni
   predefinite vengono trattate come di qualità Bassa e scartate dal filtro sulla qualità Alta. In questa scheda si
   decide come trattarle.

Scheda 5 · Output
~~~~~~~~~~~~~~~~~

.. image:: ../img/pianificazione_ms3_output.png
  :width: 700
  :align: center

- **GeoPackage**: il file dei risultati; viene proposto nella cartella del progetto con il nome
  ``MS3_plan_<data>_<ora>.gpkg``. Se il file esiste, le sue tabelle del plugin vengono sostituite (le altre tabelle
  del GeoPackage restano).
- **Tipo per colorare le zone**: il campo ``nXXX`` (oppure il totale ``nTOT``) usato come stile predefinito.
- **Tabelle scritte**: le dieci tabelle dei risultati, tutte selezionate in modo predefinito.
- **Stili**: nel GeoPackage viene salvato uno stile per ogni campo ``nXXX``; in QGIS si cambiano da *Proprietà
  layer* › *Simbologia* › *Stile* › *Carica stile* › *Dal database*.
- **CSV**: scrive i report per zona anche in formato CSV (separatore punto e virgola), accanto al GeoPackage.
- **Carica i risultati**: i layer vengono aggiunti al progetto in un gruppo *MS3 - <comune>*.
- **Report HTML**: il report dei passaggi, salvato accanto al GeoPackage e, se richiesto, aperto nel browser.

Scheda 6 · Esecuzione
~~~~~~~~~~~~~~~~~~~~~

.. image:: ../img/pianificazione_ms3_esecuzione.png
  :width: 700
  :align: center

L'elaborazione procede in background. Il registro riporta, modulo per modulo, quante indagini, PC e zone sono stati
elaborati, e gli avvisi (in arancione). Il pulsante **Interrompi** ferma il calcolo; a fine esecuzione si attivano i
pulsanti per aprire il report e la cartella dei risultati.

Scheda Info
~~~~~~~~~~~

Riporta gli autori, la citazione degli algoritmi e i riferimenti.

Il GeoPackage dei risultati
"""""""""""""""""""""""""""

.. list-table::
   :header-rows: 1
   :widths: 28 12 60

   * - Tabella
     - Geometria
     - Campi principali
   * - ``indagini_puntuali_complete``
     - punti
     - ``id_spu``, ``id_indpu``, ``tipo_ind``, ``qualita_nu``, ``qualita_label``, ``Tipo_z``, ``Tipo_i``,
       ``Zona_Lv1`` (``STAB`` / ``INSTAB`` / ``ND``)
   * - ``indagini_lineari_complete``
     - linee
     - come sopra, con ``id_sln`` e ``id_indln``
   * - ``pc_tipo1``, ``pc_tipo2``
     - punti
     - ``Tipo_PC`` (1, 2 o 3), ``Tipo_z``, ``Tipo_i``, ``zona_flag`` (``stab`` / ``instab`` / ``none``)
   * - ``pc_associati_tipo1``, ``pc_associati_tipo2``
     - punti
     - ``Tipo_z``, ``Tipo_i``, ``Tipo_PC``, un campo ``nXXX`` per ogni tipo (ad esempio ``nS``, ``nMASW``,
       ``nHVSR``), ``id_indagini`` (elenco), ``qualita_num``, ``qualita_label`` (``ND`` se nessuna indagine)
   * - ``report_mops``, ``report_instab``
     - tabella
     - ``Tipo_z`` / ``Tipo_i``, ``nXXX``, ``nTOT``, ``id_indagini``
   * - ``zone_stabili_report``, ``zone_instabili_report``
     - poligoni
     - zone ritagliate sull'area e unite per tipo, con gli stessi conteggi; 0 dove non ci sono indagini
   * - ``ms3_parametri``
     - tabella
     - parametri usati, versione del plugin, data, area e tabelle delle zone
   * - ``layer_styles``
     - tabella
     - stili QGIS salvati (uno per campo ``nXXX``)

Per trovare i PC senza indagini basta filtrare ``pc_associati_tipo1`` con ``"id_indagini" = ''``. Ogni PC scoperto
indica un intorno (il raggio di ricerca) dove cercare dati pregressi o collocare una nuova indagine.

Il report HTML
""""""""""""""

.. image:: ../img/pianificazione_ms3_report.png
  :width: 700
  :align: center

A ogni esecuzione viene scritto il file ``<nome GeoPackage>_report.html``: un file unico, apribile con qualsiasi
browser e stampabile, che spiega i passaggi eseguiti con tabelle, grafici e mappe. Le sezioni sono: sintesi, dati di
partenza, un capitolo per ciascuno dei quattro moduli con la spiegazione del passaggio, le **indicazioni per la
campagna di indagini** (MOPS senza indagini del tipo di riferimento ed elenco dei PC scoperti con le coordinate), il
contenuto del GeoPackage, i parametri usati e la citazione degli algoritmi. Nelle mappe e nei grafici, passando il
mouse su un elemento compare il dettaglio.

Consigli e problemi frequenti
"""""""""""""""""""""""""""""

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Situazione
     - Che cosa fare
   * - Area di studio non indicata
     - Caricare il perimetro nel progetto o usare *Apri file...* nella scheda 1.
   * - Sistema di riferimento geografico (gradi)
     - Lo strumento si ferma: il database deve essere in un sistema di riferimento proiettato (metri).
   * - Molte indagini senza ``attend_mis``
     - Scegliere nella scheda 4 se trattarle come di qualità Bassa, Media, Alta o escluderle, oppure disattivare il
       filtro sulla qualità.
   * - Moltissimi PC Tipo 3
     - Le MOPS sono frammentate in poligoni piccoli rispetto al passo: valutare un passo più fitto o una zonazione
       accorpata. Il report lo segnala.
   * - Nessuna zona instabile
     - Le opzioni sulle zone instabili non hanno effetto; ``zone_instabili_report`` e ``report_instab`` restano vuoti.
   * - Rieseguire con altri parametri
     - Con lo stesso GeoPackage i layer del gruppo vengono tolti, riscritti e ricaricati; con un nuovo nome di file
       ogni prova resta in un GeoPackage separato.
   * - Ripetere la stessa elaborazione
     - *Salva parametri...* crea un file JSON; la tabella ``ms3_parametri`` del GeoPackage conserva comunque i
       parametri usati.

Metodo in breve
"""""""""""""""

1. **Layer completi delle indagini**: ogni indagine riceve la geometria del sito, la qualità (classe peggiore di
   ``attend_mis`` tra i suoi parametri) e la zona: ``Zona_Lv1`` = ``INSTAB`` se interseca una zona instabile,
   altrimenti ``STAB`` se interseca una MOPS, altrimenti ``ND``.
2. **Rete dei PC**: due griglie regolari sull'area (Tipo 1 e Tipo 2); i centri delle celle dentro l'area diventano PC e,
   con l'opzione disattivata, si tolgono quelli in zona instabile. Ogni poligono di zona senza PC riceve un PC Tipo 3;
   con le zone instabili escluse il punto è posto nella parte della MOPS esterna a esse.
3. **Associazione**: per ogni PC si contano le indagini dei tipi della sua famiglia entro il raggio, coerenti con la
   zona del PC (priorità ``INSTAB`` su ``STAB``) e di qualità sufficiente.
4. **Sintesi**: gli identificativi associati sono raccolti per ``Tipo_z`` e ``Tipo_i`` senza doppi conteggi; le zone
   sono ritagliate sull'area, unite per tipo e colorate per numero di indagini.

Citazione
"""""""""

Gli algoritmi sono stati sviluppati da A. Porchia, A. D'Agostino, G. Tortorici, E. Peronace, G. Ortolano e S. Catalano
(Università di Catania - DBGES; CNR-IGAG) e sono stati integrati in MzS Tools da
G. Cosentino e F. Pennica. Chi utilizza i risultati è invitato a citare:

Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E., Ortolano, G., & Catalano, S. (2026). *Python modules for
GIS-based planning of Level 3 Seismic Microzonation investigation campaigns* (Version 1.0.0). Zenodo.
https://doi.org/10.5281/zenodo.18214590
