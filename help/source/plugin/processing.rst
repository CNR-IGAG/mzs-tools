.. _processing:

Algoritmi di Processing
-----------------------

A partire dalla versione **2.1.0**, MzS Tools aggiunge a QGIS un *provider* di Processing, che rende disponibili gli
strumenti del plugin come algoritmi del framework Processing di QGIS.

Il provider contiene un gruppo iniziale di algoritmi pensati soprattutto per la **gestione di più progetti**:
aggiornamento, creazione da progetti standard ed esportazione nella struttura standard di molti progetti in un'unica
operazione, **senza doverli aprire in QGIS**, un algoritmo per la **pulizia topologica** di layer poligonali e un
algoritmo per il **report delle indagini** e un algoritmo per la **pianificazione delle indagini MS3**. Altri strumenti di elaborazione verranno aggiunti al provider nelle
prossime versioni del plugin.

Gli algoritmi si trovano nel pannello **Strumenti di Processing** (menu **Processing → Strumenti**), nel gruppo
**MzS Tools**:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Gruppo
     - Algoritmi
   * - Gestione progetti
     - *Aggiorna progetto MzS Tools*, *Aggiorna i progetti MzS Tools di una cartella*
   * - Importazione da progetto standard
     - *Crea progetto MzS Tools da progetto standard*, *Crea progetti MzS Tools dai progetti standard di una cartella*
   * - Esportazione in progetto standard
     - *Esporta progetto MzS Tools in progetto standard*, *Esporta i progetti MzS Tools di una cartella in progetti
       standard*
   * - Geometrie
     - *Pulizia topologica dei poligoni*
   * - Indagini
     - *Report indagini (tabelle, grafici e colonne stratigrafiche)*, *Pianificazione indagini MS3 (punti di controllo)*

.. image:: ../img/processing_provider.png
    :align: center
    :width: 400

I gruppi di gestione, importazione ed esportazione dei progetti comprendono due algoritmi:

- un algoritmo che elabora **un singolo progetto**: può essere eseguito anche in **modalità batch** (pulsante
  *Esegui come processo batch...* della finestra dell'algoritmo), indicando un progetto per ogni riga;
- un algoritmo che **cerca i progetti in una cartella**, comprese le sue sottocartelle, e li elabora uno dopo l'altro.
  Un errore su un progetto non interrompe l'elaborazione dei successivi: al termine il registro dell'algoritmo riporta
  il numero di progetti elaborati, saltati e non riusciti, e l'elenco dei progetti non riusciti.

La descrizione di ogni parametro è riportata nel pannello di aiuto della finestra dell'algoritmo.

.. Note:: Gli algoritmi lavorano direttamente sui file dei progetti e non modificano il progetto aperto in QGIS.
   Si consiglia comunque di lavorare su copie dei dati o di mantenere attiva la creazione delle copie di backup.

Aggiornamento dei progetti
""""""""""""""""""""""""""

Gli algoritmi *Aggiorna progetto MzS Tools* e *Aggiorna i progetti MzS Tools di una cartella* aggiornano i progetti
(file ``progetto_MS.qgz``) alla versione corrente del plugin, eseguendo le stesse operazioni dell'aggiornamento proposto
da MzS Tools all'apertura di un progetto realizzato con una versione precedente.

- Se è attiva l'opzione *Crea una copia di backup del progetto prima dell'aggiornamento* (attiva in modo predefinito),
  prima dell'aggiornamento viene creata, accanto alla cartella del progetto, una cartella di backup denominata
  ``<progetto>_backup_v<versione>_<data e ora>``. Le cartelle di backup vengono ignorate nella ricerca dei progetti.
- I progetti già aggiornati alla versione corrente non vengono modificati.
- I progetti realizzati con versioni di MzS Tools precedenti alla **2.0.0** vengono saltati: per aggiornarli è necessario
  aprirli in QGIS con il plugin MzS Tools.
- Il progetto aperto in QGIS viene saltato: per aggiornarlo si utilizza la finestra di aggiornamento proposta dal plugin.

Creazione di progetti da progetti standard
""""""""""""""""""""""""""""""""""""""""""

Gli algoritmi *Crea progetto MzS Tools da progetto standard* e *Crea progetti MzS Tools dai progetti standard di una
cartella* creano un nuovo progetto MzS Tools per ogni progetto standard (shapefile e dati delle indagini
``CdI_Tabelle``) e vi importano tutti i dati presenti, come lo strumento di :ref:`importazione`.

- Il codice ISTAT del comune viene individuato dagli identificativi dei siti di indagine (campi ``ID_SPU`` e ``ID_SLN``).
  Con l'algoritmo per un singolo progetto è possibile indicarlo esplicitamente.
- Il nuovo progetto viene creato nella cartella di output, in una cartella denominata ``<codice ISTAT>_<Comune>``. Se la
  cartella esiste già, il progetto standard viene saltato.
- Il parametro *Fonte dei dati delle indagini* consente di scegliere da quale fonte importare i dati delle indagini:
  database SQLite (``CdI_Tabelle.sqlite``), database Access (``CdI_Tabelle.mdb``) o file CSV. Con l'opzione
  *Automatica* viene utilizzata la prima fonte disponibile, nell'ordine SQLite, Access, CSV. I file CSV vengono cercati
  nella sottocartella ``CSV`` del progetto standard; con l'algoritmo per un singolo progetto è possibile indicare una
  cartella diversa.
- Per i database Access protetti è possibile indicare la password; l'autore dello studio e il suo indirizzo email
  vengono inseriti nei metadati dei nuovi progetti.
- L'algoritmo per le cartelle considera progetto standard ogni cartella che contiene una sottocartella ``Indagini``; la
  cartella di output e i progetti MzS Tools presenti nella cartella non vengono esaminati.
- Se l'importazione dei dati non va a buon fine, il progetto creato viene comunque mantenuto. Il report
  dell'importazione viene salvato nella cartella ``Allegati/log`` del nuovo progetto. Se l'algoritmo viene annullato
  dall'utente, il progetto incompleto viene invece eliminato.

.. Note:: L'importazione dei dati delle indagini dal database Access richiede Java e le librerie Python di MzS Tools
   (vedi: :ref:`plugin-deps`).

Esportazione dei progetti in progetti standard
""""""""""""""""""""""""""""""""""""""""""""""

Gli algoritmi *Esporta progetto MzS Tools in progetto standard* e *Esporta i progetti MzS Tools di una cartella in
progetti standard* esportano i progetti nella struttura prevista dagli Standard MS, come lo strumento di
:ref:`esportazione`.

- Ogni progetto viene esportato nella cartella di output, in una cartella denominata
  ``<codice ISTAT>_<Comune>_S42_Shapefile``, contenente gli shapefile, il database delle indagini ``CdI_Tabelle`` e gli
  allegati previsti dagli Standard MS. Se la cartella esiste già, al nome viene aggiunta la data e l'ora.
- Il parametro *Formato di output dei dati delle indagini* consente di scegliere tra database SQLite
  (``CdI_Tabelle.sqlite``) e database Access (``CdI_Tabelle.mdb``). L'esportazione in formato Access richiede Java e le
  librerie Python di MzS Tools (vedi: :ref:`plugin-deps`).
- I progetti che devono essere aggiornati alla versione corrente di MzS Tools vengono saltati: è possibile aggiornarli
  in precedenza con gli algoritmi di aggiornamento.
- Il report dell'esportazione viene salvato nella cartella ``Allegati/log`` di ogni progetto.

.. tip:: E\' consigliabile effettuare il :ref:`controllo-allegati` dei progetti prima di eseguire l'esportazione.

.. _processing-pulizia-topologica:

Pulizia topologica di layer poligonali
""""""""""""""""""""""""""""""""""""""

L'algoritmo *Pulizia topologica dei poligoni* (gruppo *Geometrie*) esegue la stessa elaborazione dello strumento di
:ref:`pulizia-topologica`, ma su **qualsiasi layer poligonale** (ad esempio shapefile di un progetto standard) e
**senza modificare i layer di input**: il risultato viene salvato in nuovi layer.

- Il **Layer poligonale** è obbligatorio: vengono rimosse le sovrapposizioni tra i suoi poligoni.
- Il **Secondo layer poligonale** è facoltativo: se indicato (ad esempio Instab insieme a Stab), i due layer vengono
  elaborati insieme, vengono rimosse anche le sovrapposizioni tra i due layer e prevale il layer scelto in *Layer
  prevalente*. In questo caso è obbligatorio anche l'output *Secondo layer ripulito*.
- La **Regola per le sovrapposizioni** stabilisce se nelle sovrapposizioni tra i poligoni di uno stesso layer prevale il
  poligono più piccolo o quello più grande.
- Le soglie (area minima dei poligoni, area massima dei vuoti, tolleranza di semplificazione) sono espresse nelle unità
  del **SR di lavoro**, che deve essere proiettato: se non indicato viene usato il SR del primo layer. Un valore pari a
  0 disattiva il passaggio corrispondente.

Oltre ai layer ripuliti, che mantengono gli attributi originali, l'algoritmo può creare facoltativamente un layer con
l'unione dei due layer ripuliti (con il campo ``LAYER_SRC`` che indica il layer di origine) e il layer delle **Aree
modificate** (aree aggiunte e rimosse da ogni poligono e poligoni eliminati). Il registro dell'algoritmo riporta un
riepilogo dell'elaborazione e il numero di elementi modificati ed eliminati per ogni layer. Gli elementi con geometria
nulla, vuota o non poligonale non vengono elaborati: sono copiati invariati nei layer di output (con la geometria
nulla se non poligonale) e il registro ne riporta il numero.

.. _processing-report-indagini:

Report indagini
"""""""""""""""

L'algoritmo *Report indagini (tabelle, grafici e colonne stratigrafiche)* (gruppo *Indagini*) crea lo stesso report
dello strumento :ref:`report-indagini`, a partire dal file di un progetto MzS Tools (``progetto_MS.qgz``) che non
deve essere aperto in QGIS. L'algoritmo può quindi essere eseguito in **modalità batch**, ad esempio per creare i
report di più tipi di indagine o di più progetti in un'unica operazione.

- Il **Tipo di indagine** (``tipo_ind``) va indicato con il codice, ad esempio ``SMS`` (valore predefinito), ``MASW``,
  ``S``; se nel database non ci sono indagini del tipo indicato, il messaggio di errore riporta i tipi presenti.
- Le opzioni *Codice del parametro*, *Scala di profondità comune a tutti i grafici* e *Tolleranza per le colonne
  stratigrafiche identiche* corrispondono a quelle della finestra dello strumento.
- Se si indica la **Cartella per i disegni PDF e PNG delle colonne stratigrafiche**, vi vengono salvati i disegni delle
  colonne stratigrafiche SMS; se non indicata, i disegni non vengono creati.
- Il **Report HTML** viene salvato sempre in formato ``.html``.
- Il progetto deve essere aggiornato alla versione corrente di MzS Tools: è possibile aggiornarlo in precedenza con gli
  algoritmi di aggiornamento.

Oltre al report, l'algoritmo restituisce il numero di indagini e il numero di anomalie rilevate nei dati (vedi:
:ref:`report-indagini`).

.. _processing-pianificazione-ms3:

Pianificazione indagini MS3 con Processing
""""""""""""""""""""""""""""""""""""""""""

L'algoritmo *Pianificazione indagini MS3 (punti di controllo)* (gruppo *Indagini*) esegue la stessa elaborazione dello
strumento :ref:`pianificazione-ms3`, a partire dal file di un progetto MzS Tools (``progetto_MS.qgz``) che non deve
essere aperto in QGIS, e può quindi essere utilizzato anche in **modalità batch**.

- L'**Area di studio MS3** è un qualsiasi layer poligonale, anche con un sistema di riferimento diverso da quello del
  database, che deve essere proiettato (passi e raggi sono in metri).
- I **tipi di indagine** dei PC Tipo 1 e Tipo 2 si indicano con i codici ``tipo_ind`` separati da virgola o spazio (ad
  esempio ``S,SS,SC,DH,MASW`` e ``HVSR``); il **tipo per colorare le zone** può essere un codice oppure ``TOT`` per il
  conteggio totale.
- Le altre opzioni (zone di Livello 1 o 2-3, passi delle maglie, PC Tipo 3, PC e indagini in zona instabile, filtro e
  gestione della qualità, raggio e tolleranza) corrispondono a quelle della finestra dello strumento.
- Il **GeoPackage** dei risultati è sempre scritto con gli stili salvati nel database; il **report HTML** e i file
  **CSV** sono facoltativi. Se il GeoPackage esiste già, le sue tabelle del plugin vengono sostituite; nell'interfaccia
  di QGIS i layer già caricati dallo stesso file vengono prima rimossi dal progetto aperto. L'algoritmo non carica i
  risultati nel progetto.
- Il progetto deve essere aggiornato alla versione corrente di MzS Tools: è possibile aggiornarlo in precedenza con gli
  algoritmi di aggiornamento.

Oltre ai file, l'algoritmo restituisce il numero di PC associati di Tipo 1 e di Tipo 2 e quanti di essi sono rimasti
senza indagini.

Modelli e qgis_process
""""""""""""""""""""""

Come tutti gli algoritmi di Processing, gli algoritmi di MzS Tools possono essere utilizzati nel **Modellatore grafico**
di QGIS, per concatenare più operazioni (ad esempio l'aggiornamento e la successiva esportazione dei progetti di una
cartella): gli algoritmi di gestione, importazione ed esportazione dei progetti restituiscono in output la cartella
elaborata o creata, che può essere utilizzata come input dell'algoritmo successivo.

Gli algoritmi possono essere eseguiti anche da riga di comando, senza avviare l'interfaccia di QGIS, tramite
``qgis_process``. Il nome da usare per abilitare il plugin è quello della cartella in cui è installato, ``MzSTools``
(i nomi degli algoritmi, ad esempio ``mzs_tools:update_projects_in_folder``, non cambiano). Ad esempio, per aggiornare
tutti i progetti di una cartella:

.. code-block:: console

   qgis_process plugins enable MzSTools
   qgis_process run mzs_tools:update_projects_in_folder -- INPUT_FOLDER=/percorso/progetti BACKUP=true

L'elenco degli algoritmi disponibili e la descrizione dei relativi parametri si ottengono con:

.. code-block:: console

   qgis_process list
   qgis_process help mzs_tools:update_projects_in_folder
