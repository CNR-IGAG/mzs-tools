.. _cruscotto-progetto:

Cruscotto del progetto
----------------------

Il **Cruscotto del progetto** è un pannello che riassume lo stato dello studio di MS del progetto corrente: numero di
siti, indagini, parametri e zone, grafici sulle indagini e sulla zonazione, avanzamento degli elaborati richiesti e un
insieme di **controlli di conformità** agli Standard MS 4.2.

.. Warning:: Il cruscotto del progetto è una **funzionalità sperimentale** e potrebbe essere ancora incompleto o
  impreciso. Suggerimenti e segnalazioni di errori sono benvenuti sul
  `repository GitHub del plugin <https://github.com/CNR-IGAG/mzs-tools/issues/>`_.

  Il punteggio di conformità e i controlli servono da **guida** durante lo svolgimento dello studio: **non garantiscono
  in alcun modo** che lo studio superi i controlli ufficiali di validazione.

Il pannello si apre e si chiude con il pulsante |ico_dashboard| **Cruscotto del progetto** della toolbar di MzS Tools;
è disponibile solo con un progetto MzS Tools aperto.

.. |ico_dashboard| image:: ../img/ico_dashboard.png
  :height: 25

I dati vengono letti dal database del progetto all'apertura del pannello e aggiornati automaticamente ogni volta che
si salvano le modifiche di un layer del progetto. Gli strumenti in alto permettono di:

* **Aggiorna**: rilegge i dati e ripete i controlli;
* **Controlli geometrici**: esegue in background i controlli sulle geometrie (vedi :ref:`cruscotto-progetto-conformita`);
* **Esporta report HTML**: salva un report con tutti i contenuti del cruscotto, consultabile con un browser e
  stampabile.

Riepilogo
"""""""""

La scheda **Riepilogo** mostra, sotto l'avviso sulla natura sperimentale dello strumento, il comune (o i comuni) del
progetto e il percorso della cartella del progetto, seguiti da:

* **Conformità**: il punteggio di conformità e il numero di controlli non superati, distinti per gravità (errori,
  avvisi, note). Il punteggio è la percentuale dei controlli superati, pesata in base alla gravità: un controllo con
  gravità *errore* vale 3, un *avviso* vale 1; le *note* e i controlli non eseguiti non sono considerati;
* **Dati principali**: il numero di siti, indagini e parametri (puntuali e lineari), di record HVSR, di punti delle
  curve, di zone di livello 1 e di livello 2/3, di elementi della Carta geologico-tecnica e di file allegati;
* **Elaborati**: l'avanzamento degli elaborati dello studio (Carta delle indagini, Carta geologico-tecnica, Carta di
  livello 1, Carte di livello 2/3, metadati, carte esportate). Ogni barra conta i criteri soddisfatti, cioè la
  presenza dei dati richiesti e il superamento dei relativi controlli; sotto la barra sono indicati i dati mancanti e
  i controlli non superati, mentre passando con il mouse sulla barra viene mostrato l'elenco completo dei criteri. Per
  i **metadati** viene indicato il numero di campi obbligatori compilati; per le **carte esportate**, il numero di
  file PDF presenti nella cartella ``Allegati/Plot`` rispetto a quelli previsti per i livelli dello studio;
* **Stato**: le versioni del progetto, del plugin e del database, la data dell'ultimo aggiornamento della struttura
  del progetto e dell'ultima modifica del database;
* **Metadati dello studio**: i principali campi compilati del record dei metadati (descrizione, autore, date, scala,
  sistema di riferimento, parole chiave, ecc.). I metadati si modificano con lo strumento *Modifica i metadati del
  progetto* (vedi :ref:`metadata-edit`).

.. image:: ../img/dashboard_progetto.png
  :width: 350
  :align: center

Indagini e Zonazione
""""""""""""""""""""

La scheda **Indagini** contiene i grafici delle indagini per classe, dei tipi di indagine e dei parametri più
frequenti, delle indagini per anno (le indagini con data non nota sono indicate con *n.d.*) e la **completezza dei
dati**: indagini con documento allegato, documenti allegati effettivamente presenti, indagini con parametri, con data
nota e, per le indagini puntuali, con l'intervallo di profondità.

La scheda **Zonazione** mostra la superficie delle zone di livello 1 (MOPS) per categoria di zona (zone stabili,
zone suscettibili di amplificazione, instabilità di versante, liquefazione, faglie attive e capaci, altre instabilità)
e per codice di zona, con la percentuale della superficie comunale coperta, e la superficie delle zone di livello 2/3
per categoria, il numero di zone per livello e la distribuzione dei fattori di amplificazione (FA).

.. image:: ../img/dashboard_progetto_zonazione.png
  :width: 350
  :align: center

.. _cruscotto-progetto-conformita:

Conformità
""""""""""

La scheda **Conformità** elenca i controlli, raggruppati per tema:

* **Progetto**: versione del progetto, struttura del database e presenza dei layer, delle relazioni e dei dati del
  comune richiesti da MzS Tools. Questi controlli vengono eseguiti anche all'apertura del progetto: se vengono rilevati
  problemi, un messaggio li segnala e il pulsante **Mostra i problemi** apre il cruscotto su questa sezione;
* **Indagini (CdI)**: codici ISTAT dei siti, ID compilati e univoci, record collegati a un record padre mancante,
  codici di classe e tipo di indagine e di tipo di parametro, parametri più profondi della propria indagine, siti
  senza indagini, indagini senza parametri, parametri senza valore, documenti allegati mancanti o non trovati,
  indagini con data non nota;
* **Carta geologico-tecnica (CGT)**: codici di tipo, stato e genesi degli elementi, stato e genesi compilati solo per
  i terreni di copertura, codici non presenti negli Standard 4.2;
* **Microzonazione sismica (MS)**: presenza delle zone di livello 1, codici delle zone, fattori di amplificazione,
  categoria di sottosuolo, spettri rappresentativi e parametri di instabilità richiesti ai diversi livelli;
* **Metadati**: presenza del record dei metadati, compilazione dei campi obbligatori, sistema di riferimento
  EPSG:32633;
* **Geometrie**: geometrie vuote o non valide, sovrapposizioni tra i poligoni dei layer Stab, Instab e Geotec e tra
  zone stabili e instabili, siti di indagine esterni al comune, presenza di un'indagine SMS in ogni zona suscettibile
  di amplificazione, zone di livello 2/3 esterne alle zone di livello 1. Le sovrapposizioni tra poligoni possono
  essere corrette con lo strumento di :ref:`pulizia-topologica`.

Per ogni controllo sono indicati la gravità (icona rossa per gli errori, arancione per gli avvisi, blu per le note,
grigia per i controlli non eseguiti), il livello di approfondimento dello studio a cui si applica e il numero di
elementi che non lo superano. Espandendo un controllo vengono elencati gli elementi coinvolti: con un **doppio clic**
su un elemento, questo viene selezionato e mostrato sulla mappa. Passando con il mouse su un controllo ne viene
mostrata la descrizione. L'opzione **Mostra solo i controlli non superati** nasconde i controlli superati.

I **controlli geometrici** possono richiedere tempo, per questo non vengono eseguiti automaticamente: si avviano con
il pulsante **Controlli geometrici** e vengono eseguiti in background, senza bloccare QGIS. Fino all'esecuzione sono
indicati come non eseguiti e non contribuiscono al punteggio di conformità. Se i dati vengono modificati dopo
l'esecuzione, il pannello segnala che i risultati potrebbero non essere aggiornati.

.. image:: ../img/dashboard_progetto_conformita.png
  :width: 350
  :align: center
