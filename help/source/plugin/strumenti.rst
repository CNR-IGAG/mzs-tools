Strumenti del plugin
--------------------

Toolbar
"""""""

All'attivazione del plugin MzS Tools viene visualizzata nell'interfaccia di QGIS una **toolbar** contenente una serie di strumenti:

.. image:: ../img/plugin_toolbar.png
  :align: center

.. Note:: Se la toolbar non è presente nell'interfaccia di QGIS, è possibile riattivarla tramite il menu **Visualizza → Barre degli strumenti**.

Gli strumenti richiamabili tramite la toolbar sono:

.. |ico1| image:: ../../../mzs_tools/resources/icons/ico_nuovo_progetto.png
  :height: 25

.. |ico2| image:: ../../../mzs_tools/resources/icons/ico_importa.png
  :height: 25

.. |ico3| image:: ../../../mzs_tools/resources/icons/ico_esporta.png
  :height: 25

.. |ico4| image:: ../../../mzs_tools/resources/icons/ico_edita.png
  :height: 25

.. |ico5| image:: ../../../mzs_tools/resources/icons/ico_salva_edita.png
  :height: 25

.. |ico6| image:: ../../../mzs_tools/resources/icons/ico_xypoint.png
  :height: 25

.. |ico7| image:: ../../../mzs_tools/resources/icons/mActionOptions.png
  :height: 25

.. |ico8| image:: ../../../mzs_tools/resources/icons/ico_info.png
  :height: 25

.. |ico9| image:: ../img/plugin_toolbar_layers_button.png
  :height: 25

.. |ico10| image:: https://docs.qgis.org/3.34/it/_images/mActionFormView.png
  :height: 25

.. |ico11| image:: ../img/ico_dashboard.png
  :height: 25

.. |ico12| image:: ../img/ico_survey_report.png
  :height: 25

.. |ico13| image:: ../img/ico_ms3_planning.png
  :height: 25

.. |ico14| image:: ../img/plugin_toolbar_data_button.png
  :height: 25

|ico1| **Strumenti per la gestione del progetto**: Questo menu contiene gli strumenti per la creazione di un nuovo
progetto, per l'apertura di un progetto esistente, strumenti di gestione dei backup e degli allegati e per la modifica
dei metadati del progetto.

|ico9| **Strumenti di gestione dei layer**: Questo menu contiene alcuni strumenti per la gestione dei layer e dei layout di stampa del progetto QGIS.

|ico14| **Gestione dati**: Questo menu contiene gli strumenti per l'importazione e l'esportazione dei dati, il cruscotto
dati delle indagini, il report delle indagini e la pianificazione delle indagini MS3.

|ico11| **Cruscotto del progetto** (sperimentale): apre un pannello con le statistiche del progetto, l'avanzamento
degli elaborati e i controlli di conformità agli Standard MS → :ref:`cruscotto-progetto`

|ico7| **Strumenti di utilità** → :ref:`plugin-settings`

Strumenti di gestione del progetto
""""""""""""""""""""""""""""""""""

.. image:: ../img/plugin_toolbar_project_menu.png
  :width: 350
  :align: center

- **Nuovo progetto**: avvia la procedura guidata per la creazione di un nuovo progetto MzS Tools. Vedi: :ref:`nuovo-progetto`
- **Apri un progetto basato su 'Standard MS'**: questo strumento permette di importare uno studio di MS esistente, la
  cui struttura sia conforme agli Standard MS. Lo strumento crea un nuovo progetto MzS Tools per il comune indicato e
  successivamente avvia in modo automatico l'importazione dei dati.
- **Unisci progetti MzS Tools**: crea un nuovo progetto multicomunale a partire da più progetti MzS Tools esistenti, ciascuno
  relativo ad un singolo comune. Vedi: :ref:`unione-progetti`
- **Backup database**: effettua il backup del solo database del progetto corrente.
- **Backup progetto**: effettua il backup completo del progetto corrente.
- **Controllo dei file allegati**: avvia lo strumento di controllo dei file allegati. Vedi: :ref:`controllo-allegati`
- **Modifica i metadati del progetto**: apre la finestra di modifica dei metadati del progetto. Vedi: :ref:`metadata-edit`

Strumenti di gestione dei layer
"""""""""""""""""""""""""""""""

.. image:: ../img/plugin_toolbar_layers_menu.png
  :width: 450
  :align: center

- **Ripristina/Sostituisci i layer di default del progetto MzS Tools**: in caso di problemi rilevati a livello dei
  layer fondamentali del progetto (ad esempio a causa di modifiche accidentali o cancellazioni), questo strumento
  consente di ripristinare automaticamente i gruppi di layer richiesti senza influire sui dati esistenti.
- **Carica i layout di stampa di default di MzS Tools**: aggiunge al progetto QGIS corrente i layout di stampa di
  default forniti dal plugin, conservando i layout esistenti.
- **Pulizia topologica dei poligoni**: rimuove sovrapposizioni e duplicati, poligoni piccoli e piccoli vuoti nei layer
  delle zone stabili e instabili e delle unità geologico-tecniche, con anteprima delle modifiche e backup automatico
  del database. Vedi: :ref:`pulizia-topologica`
- **Carica servizi WMS/WFS**: apre una finestra di dialogo per l'aggiunta di una serie di servizi WMS o WFS utili al
  progetto corrente.

.. Note:: L'integrità del progetto (versione, database, layer e relazioni) viene controllata automaticamente all'apertura
  del progetto e dal :ref:`cruscotto-progetto`.

Gestione dati
"""""""""""""

.. image:: ../img/plugin_toolbar_data_menu.png
  :width: 450
  :align: center

- |ico2| **Importa dati da un progetto esistente**: importa i dati di uno studio conforme agli Standard MS nel progetto
  corrente. Vedi: :ref:`importazione`
- |ico3| **Esporta dati in una struttura di progetto standard**: esporta il progetto corrente nella struttura di
  archiviazione prevista dagli Standard MS. Vedi: :ref:`esportazione`
- |ico10| **Cruscotto dati delle indagini**: apre un pannello per consultare e modificare siti, indagini e parametri,
  con il log grafico delle indagini. Vedi: :ref:`cruscotto-indagini`
- |ico12| **Report indagini**: crea un report HTML con le indagini di un tipo, le colonne stratigrafiche SMS per Tipo_z,
  i profili di Vs con la categoria di sottosuolo NTC 2018 e i disegni PDF e PNG delle colonne stratigrafiche. Vedi:
  :ref:`report-indagini`
- |ico13| **Pianificazione indagini MS3**: individua le lacune del database delle indagini con la rete di Punti di
  Controllo e crea un GeoPackage con i conteggi per PC e per zona e un report HTML. Vedi: :ref:`pianificazione-ms3`

Strumenti di utilità
""""""""""""""""""""

- |ico7| **Impostazioni di MzS Tools**: apre la finestra delle impostazioni del plugin. Vedi: :ref:`plugin-settings`
- **Controllo dipendenze plugin**: verifica che le librerie esterne e la Java Runtime Environment richiesti
  dal plugin siano correttamente installate e funzionanti. Vedi: :ref:`plugin-deps`
- |ico8| **Aiuto di MzS Tools**: apre una finestra contenente una serie di informazioni utili sul plugin, compreso
  l'accesso alla documentazione.

Interfacce di inserimento dati
""""""""""""""""""""""""""""""

Per ogni layer di un progetto generato dal plugin, all’interno del quale è previsto l’inserimento dati, sono impostate
una serie di funzionalità di QGIS che permettono al software di utilizzare **interfacce grafiche semplificate e
guidate** per l’inserimento delle informazioni alfanumeriche relative alle geometrie selezionate in fase di editing.

Per maggiori informazioni vai a: :ref:`editing`

Layout di stampa predisposti
""""""""""""""""""""""""""""

Il plugin mette a disposizione una serie di layout di stampa predisposti per i principali output cartografici degli
studi di MS. I layout sono accessibili tramite il menu “Progetto – Layout” di QGIS, all'interno di un progetto
generato dal plugin.

Per maggiori informazioni vai a: :ref:`layout-stampa`
