.. _editing:

Inserimento dati ed editing
---------------------------

Inserimento dati vettoriali e relativi attributi
""""""""""""""""""""""""""""""""""""""""""""""""

.. |ico-topo| image:: https://docs.qgis.org/3.34/it/_images/mIconTopologicalEditing.png
  :height: 25

Come descritto nella sezione :ref:`progetto-qgis`, il progetto generato dal plugin MzSTools è strutturato in gruppi di layer.

L\'**inserimento dei dati geografici vettoriali** necessari per lo studio di MS, secondo quanto definito dagli Standard, viene effettuato tramite i layer del gruppo
**Banca dati geografica**, utilizzando *gli strumenti di editing messi a disposizione da QGIS*.

MzS Tools associa agli strumenti di editing di QGIS una serie di *interfacce di inserimento dati personalizzate*
che aiutano nell'inserimento degli attributi e delle informazioni correlate alle geometrie.

La procedura generale per **inserire nuovi dati** consiste in:

* selezionare uno dei layer vettoriali del gruppo **Banca dati geografica** nel pannello dei layer di QGIS;
* attivare l’editing tramite lo strumento “Attiva modifiche” della toolbar di editing di QGIS;
* disegnare su mappa la geometria dell’elemento;
* una volta conclusa la digitalizzazione (tramite il pulsante destro del mouse), QGIS aprirà automaticamente
  la maschera di inserimento degli attributi relativi alla geometria appena creata; questa può essere più o meno
  articolata in base alla quantità di informazioni correlate alla geometria inserita;

  .. image:: ../img/editing2.png
      :width: 700
      :align: center

* dopo aver inserito gli attributi, premere il tasto “OK” della maschera di inserimento;
* per salvare, cliccare il pulsante “Salva modifiche” e selezionare nuovamente “Attiva modifiche” della toolbar di editing di QGIS per interrompere l'editing.

.. Tip:: Per approfondire consultare il `Manuale utente di QGIS <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/editing_geometry_attributes.html#digitizing-an-existing-layer>`_.

Per **modificare gli attributi** di una feature già esistente, è possibile procedere in questo modo:

* selezionare il layer da editare;
* attivare l’editing con lo strumento della toolbar di QGIS “Attiva modifiche”;
* "identificare" la feature da editare su mappa tramite lo strumento "Informazioni elementi" di QGIS;

  .. tip:: Per fare in modo che QGIS apra direttamente la maschera di inserimento, nel pannello “Informazioni risultati” mettere la spunta su “Apri modulo automaticamente”.

    .. image:: ../img/ident_maschera.png
        :width: 550
        :align: center

* all’interno della maschera, modificare i campi da aggiornare;

* per salvare le modifiche, cliccare sul pulsante della toolbar di QGIS “Salva modifiche vettore”.

Inserimento indagini puntuali e lineari
"""""""""""""""""""""""""""""""""""""""

Per le indagini puntuali e lineari è necessario inserire una notevole quantità di informazioni strutturate (sito, indagini, parametri), per cui in questo caso l’interfaccia di inserimento risulta più complessa, con menu a scelta multipla per i codici ed una serie di altri elementi grafici.

.. Tip:: Siti, indagini, parametri e curve possono essere consultati e modificati anche tramite il
  :ref:`cruscotto-indagini`, che li presenta in un unico pannello e mostra il log grafico delle indagini.

.. image:: ../img/siti_ind_param.png
  :width: 540
  :align: center

L'**inserimento o modifica di un sito di indagine** avviene secondo le modalità spiegate precedentemente.

Per l'**inserimento delle indagini associate ad un sito già inserito** si consiglia di procedere in questo modo:

* Selezionare il sito d’indagine con il pulsante “Informazioni risultati” di QGIS; si aprirà la maschera *Siti puntuali – attribuiti elementi*

* all'interno della maschera selezionare la scheda “Indagini Puntuali” (o Lineari)

  .. image:: ../img/siti_ind_param2.png
    :width: 840
    :align: center

* selezionare il pulsante *Attiva/disattiva modalità modifica per layer figlio* (1) e successivamente il pulsante *Aggiungi elemento figlio*, all’interno del tab “Indagini Puntuali”; si aprirà la finestra di inserimento delle informazioni dell'indagine;

* Premere il tasto *Salva modifiche layer figlio* per salvare l'indagine.

Inserimento parametri puntuali e lineari
""""""""""""""""""""""""""""""""""""""""

Una volta inserita almeno un'indagine per un sito puntuale o lineare, sarà possibile inserire i parametri associati all'indagine.

* selezionare il sito d’indagine con il pulsante *Informazioni elementi*; si aprirà la maschera *Siti puntuali – attribuiti elementi*;
* selezionare la scheda *Indagini Puntuali* (o Lineari) e successivamente selezionare il pulsante *Passa alla vista modulo*;

  .. image:: ../img/editing_vista_modulo.png
    :width: 600
    :align: center

* selezionare l'indagine dalla lista di indagini associate al sito, cliccare sulla scheda *Parametri* e sul pulsante *Passa alla vista modulo* ;

  .. image:: ../img/editing_param.png
    :width: 680
    :align: center

* selezionare il pulsante *Attiva/disattiva modalità modifica per layer figlio* e successivamente il pulsante *Aggiungi elemento figlio*, all’interno del tab Parametri Puntuali”; si aprirà la finestra di inserimento delle informazioni del parametro;

* selezionare il pulsante *Salva modifiche layer figlio* per salvare il parametro.

Inserimento delle "curve" associate ai parametri
""""""""""""""""""""""""""""""""""""""""""""""""

* selezionare il sito d’indagine su mappa tramite il pulsante di QGIS *Informazioni elementi*; si aprirà la maschera *Siti puntuali – attribuiti elementi*;
* selezionare la scheda *Indagini Puntuali* (o lineari) e successivamente selezionare il pulsante *Passa alla vista modulo*;
* selezionare la scheda *Parametri Puntuali* (o lineari) e successivamente selezionare il pulsante *Passa alla vista modulo*;
* selezionare la scheda *Curve di riferimento* e successivamente selezionare il pulsante *Passa alla vista modulo*;
* selezionare il pulsante *Attiva/disattiva modalità modifica per layer figlio* e successivamente il pulsante *Aggiungi elemento figlio*, all’interno del tab Parametri Puntuali”; si aprirà la finestra di inserimento delle informazioni del parametro;
* selezionare il pulsante *Salva modifiche layer figlio* per salvare il parametro.

.. _dati-hvsr:

Indagini a stazione singola
"""""""""""""""""""""""""""

Per le *indagini puntuali* di tipo ``HVSR`` è possibile inserire i dati riguardanti le **posizioni delle misure a stazione singola**, attraverso la scheda "Ind. stazione singola".

.. image:: ../img/hvsr1.png
    :width: 800
    :align: center

La struttura della banca dati HVSR prevede l’archiviazione di n. 4 valori di frequenze e relative ampiezze attraverso la maschera d’inserimento:

.. image:: ../img/hvsr2.png
    :width: 400
    :align: center

Le misure dei valori di rumore dovranno essere riportati nei campi F0, F1, F2 e F3 (Frequenze in Hz) e relative Ampiezze (/) A0, A1, A2, e A3.

Nel campo numerico F0 va riportato il valore f0 (Hz) con relativa ampiezza A0, nel campo F1 va riportato il valore di frequenza f1 con ampiezza A1 e così via a crescere in frequenza, per quanti sono i massimi significativi nella curva HVSR.

Nel campo numerico Fr e della relativa ampiezza Ar vanno riportati i valori di riferimento della Frequenza e dell’Ampiezza più rappresentative scelte tra F0, F1, F2, F3.

Per tale scopo sono state creati due :ref:`layout-stampa`: *Carta delle frequenze naturali dei terreni (F0)* e *Carta delle frequenze naturali dei terreni (Fr)*; il primo rappresenta la Carta delle frequenze naturali dei terreni basata sui valori di F0, il secondo rappresenta la Carta delle frequenze naturali dei terreni costruita sui valori di Fr.

Il valore ‘No Peak’ della misura si ottiene dando un valore nullo o ‘0’ (zero) al campo numerico F0 o Fr.

.. image:: ../img/hvsr3.png
    :width: 700
    :align: center

Per ulteriori informazioni sulla simbologia e sui layout cartografici per le stazioni singole: :ref:`layout-hvsr`

.. _cruscotto-indagini:

Cruscotto dati delle indagini
"""""""""""""""""""""""""""""

Il **Cruscotto dati delle indagini** è un pannello che riunisce in un unico punto siti, indagini, parametri, curve e
misure HVSR, organizzati ad albero, con il **log grafico** di ciascuna indagine. È un'alternativa alle maschere di
inserimento descritte nelle sezioni precedenti, che restano comunque disponibili: i dati sono gli stessi e le modifiche
fatte in un modo sono visibili anche nell'altro.

Il pannello si apre e si chiude con la voce **Cruscotto dati delle indagini** del menu *Gestione dati* della toolbar di
MzS Tools; è disponibile solo con un progetto MzS Tools aperto.

.. image:: ../img/dashboard_dati.png
  :width: 350
  :align: center

Elenco dei siti
===============

Nella parte superiore del pannello si sceglie se elencare i **Siti puntuali** o i **Siti lineari**. Ogni sito può
essere espanso per mostrare le sue indagini, e ogni indagine per mostrare i suoi parametri (e, per le indagini HVSR,
le misure a stazione singola). La colonna *Dettagli* riporta in sintesi il numero di indagini del sito, il tipo e
l'intervallo di profondità delle indagini, il tipo e il valore dei parametri.

Gli strumenti in alto permettono di:

* **cercare** un sito o un'indagine digitandone l'ID (anche in parte);
* creare un **nuovo sito** (vedi sotto);
* fare lo **zoom** sulla mappa sul sito corrente;
* **sincronizzare la selezione** con la mappa (attivo di default): selezionando un sito su mappa, questo viene
  evidenziato nell'elenco e, viceversa, selezionando un sito nell'elenco questo viene selezionato su mappa;
* mostrare i **problemi dei siti**: controlla le indagini di tutti i siti e segnala con un'icona di avviso i siti che
  presentano incongruenze (vedi :ref:`cruscotto-log`). Con molti siti il controllo può richiedere tempo, per questo è
  disattivato di default; le indagini vengono comunque controllate quando si espande un sito;
* **aggiornare** l'elenco.

Consultazione e modifica dei dati
=================================

Il modo più semplice per consultare i dati di un sito già presente in mappa è selezionarlo con gli strumenti di
QGIS:

#. verificare che l'opzione **sincronizzare la selezione** del cruscotto sia attiva (lo è di default);
#. nel pannello dei layer, selezionare il layer **Siti puntuali** o **Siti lineari** del gruppo *Indagini*;
#. con gli strumenti di selezione di QGIS (ad esempio *Seleziona elementi per area o singolo clic*), selezionare
   in mappa **un solo** sito (punto o linea).

Il sito viene evidenziato nell'elenco del cruscotto e i suoi dati vengono mostrati nella scheda **Dati**; da qui si
può espandere il sito per consultarne le indagini e i parametri. Se necessario, il cruscotto passa automaticamente
dall'elenco dei siti puntuali a quello dei siti lineari (o viceversa) e azzera la ricerca in corso.

.. Note:: La sincronizzazione avviene solo quando sul layer è selezionato **un solo** sito: se la selezione comprende
  più siti (o nessuno), l'elenco del cruscotto non cambia.

Selezionando un elemento nell'elenco, la scheda **Dati** mostra un riepilogo (ad esempio, per un'indagine, i
parametri presenti e l'intervallo di profondità) e la maschera con tutti i campi del record. I pulsanti in basso
permettono di:

* **Salva**: salva le modifiche;
* **Annulla**: scarta le modifiche non salvate;
* **Elimina**: elimina il record. Vengono eliminati anche tutti i record collegati (ad esempio, eliminando
  un'indagine si eliminano i suoi parametri e le relative curve): il numero di record coinvolti viene indicato nella
  richiesta di conferma. Se ai record eliminati sono collegati dei file allegati non usati da altri record, viene
  chiesto se eliminare anche i file;
* **Aggiungi**: aggiunge un elemento "figlio": un'indagine a un sito, un parametro a un'indagine; per le indagini HVSR
  è possibile scegliere tra un parametro e una misura HVSR;
* **Calcola quote**: calcola le quote s.l.m. del top e del bottom dalla quota del sito e dalle profondità inserite.

Gli **ID** dei nuovi record vengono generati automaticamente al salvataggio. Il tipo di un'indagine o di un parametro
che ha già record collegati non è modificabile, perché il cambio di tipo cambierebbe l'ID e i record collegati
resterebbero orfani.

Per i parametri di tipo litologico (``L``, ``LID``) il campo *Valore* propone l'elenco dei codici litologici. Per un
nuovo parametro, come profondità di top viene proposta la profondità di bottom più grande tra i parametri dello stesso
tipo già inseriti nell'indagine.

Al salvataggio i dati vengono controllati: i campi con **errori** (ad esempio un campo obbligatorio vuoto o una
profondità di bottom minore di quella di top) sono evidenziati in **rosso** e impediscono il salvataggio; i campi con
**avvisi** (ad esempio un file allegato non trovato) sono evidenziati in **arancione** ma il record viene salvato.
Passando con il mouse sul campo viene mostrato il messaggio.

Se si seleziona un altro elemento dell'elenco con modifiche non salvate, viene chiesto se scartarle.

Per i campi che contengono un **file allegato** (*Documento indagine*, *File tabella curve*) sono disponibili i
pulsanti per scegliere il file, aprirlo e rimuoverlo. Il file scelto viene copiato nella cartella
``Allegati/Documenti`` del progetto, con l'ID dell'indagine come prefisso del nome. Rimuovendo un allegato, viene
chiesto se rimuovere solo il collegamento o anche il file; il file non viene eliminato se è collegato anche ad altri
record.

Per i **parametri puntuali**, la scheda **Curve** permette di inserire e modificare le curve di riferimento associate,
in forma di tabella (*Condizione curva*, *Variabile X*, *Variabile Y*), con i pulsanti per aggiungere e rimuovere righe
e per salvare le curve.

.. Note:: Il cruscotto salva i dati tramite i layer del progetto. Se uno dei layer coinvolti ha modifiche non salvate
  fatte con gli strumenti di QGIS, il cruscotto lo segnala e non salva: occorre prima salvare o scartare quelle
  modifiche. Le modifiche fatte con gli strumenti di QGIS vengono invece mostrate automaticamente nel cruscotto, una
  volta salvate.

Nuovo sito
==========

Il pulsante **Nuovo sito** crea un sito del tipo selezionato (puntuale o lineare):

* per un sito puntuale, fare clic sulla mappa nel punto in cui posizionare il sito;
* per un sito lineare, fare clic sui due estremi.

Il clic destro o il tasto :kbd:`Esc` annullano l'operazione. Il nuovo sito viene selezionato nell'elenco, pronto per
l'inserimento degli altri dati e delle indagini.

.. _cruscotto-log:

Log dell'indagine
=================

Selezionando un'indagine o un parametro, la scheda **Log dell'indagine** mostra la rappresentazione grafica
dell'indagine in funzione della profondità:

* la colonna **litologica**, costruita dai parametri ``L`` / ``LID``, con i colori della Carta geologico-tecnica.
  Se l'indagine non ha parametri litologici, viene mostrata la litologia di un'altra indagine dello stesso sito,
  indicandone l'ID;
* il livello della **falda** (parametri ``SG``);
* un **profilo** dei valori numerici dei parametri (ad esempio ``VS`` per una MASW), scelto tramite il menu
  *Profilo*; per le analisi di laboratorio è disponibile anche la **granulometria** (ghiaia, sabbia, limo, argilla).

Selezionando un parametro, questo viene evidenziato nel log. Il pulsante **Esporta…** salva il log come immagine
(PNG o SVG).

.. list-table::
   :widths: 50 50
   :class: borderless
   :align: center

   * - .. image:: ../img/dashboard_log.png
          :width: 350
     - .. image:: ../img/dashboard_log_masw.png
          :width: 350

Sotto il log sono elencati gli eventuali **problemi** rilevati sull'indagine, che vengono segnalati anche con
un'icona di avviso nell'elenco delle indagini:

* nessuno strato litologico registrato, per i tipi di indagine che lo prevedono;
* strati con profondità mancante, o con top più profondo del bottom;
* codice litologico sconosciuto;
* strati sovrapposti, o lacune tra gli strati;
* primo strato che non inizia al top dell'indagine; strati che superano il bottom dell'indagine o terminano sopra di
  esso;
* file allegato non trovato;
* nessun parametro registrato per l'indagine.

Strumenti di editing avanzato
"""""""""""""""""""""""""""""

QGIS mette a disposizione una serie di strumenti di editing avanzato che aiutano l’utente nella creazione e modifica di oggetti geografici corretti e coerenti
da un punto di vista geometrico, topologico e concettuale.

.. Tip:: Si consiglia la consultazione del `Manuale utente di QGIS <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/editing_geometry_attributes.html>`_ per tutte le informazioni.

In particolare sono presenti varie impostazioni che riguardano:

* `proprietà di aggancio (snapping): <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/editing_geometry_attributes.html#snapping-properties>`_
* `modifiche topologiche <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/editing_geometry_attributes.html#topological-editing>`_
* `digitalizzazione avanzata <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/editing_geometry_attributes.html#advanced-digitizing>`_
* `proprietà Digitalizzazione del layer <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/vector_properties.html#digitizing-properties>`_

Impostazioni di aggancio (snapping)
===================================

Le impostazioni di aggancio sono raggiungibili tramite il menu ``Progetto - Opzioni di Aggancio…``. E\' possibile inoltre attivare
la *Barra degli strumenti di aggancio* di QGIS, la quale dà accesso alla maggior parte di queste funzioni.

Editing topologico
==================

Oltre alle opzioni di aggancio, la finestra di dialogo ``Opzioni di aggancio…`` e la barra degli strumenti Aggancio… permettono di abilitare / disabilitare
alcune funzionalità topologiche, quali:

* **modifica topologica**: il pulsante |ico-topo| (*Abilita Modifica Topologica*) aiuta quando si modificano e si gestiscono elementi con confini comuni.
  Con questa opzione abilitata, QGIS «rileva» i confini comuni. Quando si spostano i vertici/segmenti comuni, QGIS li sposta anche nelle geometrie degli elementi vicini.
* **controllo delle sovrapposizioni** (*overlaps*): La sovrapposizione impedisce di disegnare nuovi elementi che si sovrappongono a quelli esistenti nel layer selezionato,
  velocizzando la digitalizzazione di poligoni adiacenti.

.. image:: ../img/editing3.png
  :width: 700
  :align: center

Altre opzioni di editing topologico sono disponibili nel pannello delle `proprietà Digitalizzazione del layer <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/vector_properties.html#digitizing-properties>`_:

.. image:: ../img/proprieta_layer_digitalizzazione.png
  :width: 700
  :align: center

E\' qui possibile attivare, a seconda del tipo di geometria del layer, alcuni **Controlli topologici** per *assicurare che le geometrie inserite nel layer rispettino determinate regole*, indipendentemente dalle impostazioni
di aggancio ed editing viste in precedenza.

* "Vuoto": impedisce la presenza di vuoti (*gaps*) tra un poligono e l'altro;
* "Vertice Mancante": controlla i confini condivisi dei poligoni vicini quando un confine manca di un vertice presente sull’altro;
* "Sovrappone": impedisce le sovrapposizioni tra i poligoni vicini.

Si possono inoltre impostare altri controlli quali:

* Correzione automatica dei nodi duplicati;
* Controllo della validità delle geometrie; ad esempio, nel caso dei poligoni, questa opzione evita che si possano verificare problemi quali
  la "auto-intersezione".

.. _auto-overlaps:

Controllo delle sovrapposizioni tra layer diversi
=================================================

L'impostazione di base per il controllo delle sovrapposizioni tra poligoni è "Evita sovrapposizione sul layer attivo", che impedisce la sovrapposizione
tra elementi poligonali appartenenti allo stesso layer.

.. image:: ../img/editing4.png
  :width: 473
  :align: center

In alcuni casi può essere utile attivare l'opzione **"Segui configurazione avanzata"**, che permette di impostare regole di sovrapposizione
tra i poligoni appartenenti a *layer diversi*.

Nel caso della Microzonazione Sismica è ad esempio utile fare in modo che non vi siano sovrapposizioni tra i layer delle zone stabili e instabili.
L'impostazione, in questo caso, dovrebbe avvenire come mostrato in figura:

.. image:: ../img/config_avanzata_overlaps.png
  :align: center

Come segnalato nel `manuale di QGIS <https://docs.qgis.org/3.34/it/docs/user_manual/working_with_vector/editing_geometry_attributes.html#overlapping-control>`_,
questa impostazione è da usare con cautela in quanto si potrebbero ottenere geometrie inaspettate nel caso ci si dimentichi di deselezionare questa opzione
quando non è più necessaria.

Per questo motivo **MzS Tools effettua automaticamente l'impostazione di alcune opzioni di editing avanzato** nel momento in cui
si attiva l'editing per determinati layer:

* attivazione dell'opzione "Segui configurazione avanzata" per il controllo delle sovrapposizioni tra layer
  appartenenti ad uno stesso "gruppo" (ad esempio i layer delle zone stabili e instabili del livello 1 o del livello 2-3);
* attivazione dell'opzione "Modifica topologica" per facilitare l'editing dei poligoni aventi confini in comune ed
  evitare la presenza di vuoti tra l'uno e l'altro.

Le opzioni vengono poi **automaticamente riportate allo stato iniziale salvato nel progetto** nel momento in cui si
interrompe l'editing.

In questo modo si evitano errori topologici garantendo la corretta gestione delle sovrapposizioni tra i layer che lo
richiedono, senza però interferire con le impostazioni personali effettuate a livello di progetto.

Questo comportamento automatico può comunque essere disattivato o riattivato tramite lo strumento di configurazione di
MzS Tools (vedi: :ref:`plugin-settings`):

.. _pulizia-topologica:

Pulizia topologica dei poligoni
"""""""""""""""""""""""""""""""

Gli Standard MS non ammettono sovrapposizioni tra i poligoni di uno stesso shapefile (zone stabili, zone instabili,
unità geologico-tecniche), e le zone stabili e instabili di uno stesso livello devono formare un'unica suddivisione del
territorio, senza sovrapposizioni tra loro. Lo strumento **Pulizia topologica dei poligoni**, disponibile nel menu
|ico_layers| *Strumenti di gestione dei layer*, corregge automaticamente questi errori nei dati del progetto aperto.

.. |ico_layers| image:: ../img/plugin_toolbar_layers_button.png
  :height: 25

Nella finestra dello strumento, che può rimanere aperta mentre si consulta la mappa, occorre scegliere i **layer da
ripulire**:

* una **coppia Stab + Instab** (livello 1, oppure livelli 2-3): vengono rimosse le sovrapposizioni all'interno di ciascun
  layer e quelle tra zone stabili e instabili;
* **un singolo layer** (``stab_l1``, ``instab_l1``, ``stab_l23``, ``instab_l23`` oppure ``geotec``): vengono rimosse solo
  le sovrapposizioni tra i poligoni di quel layer, senza modificare gli altri.

Lo strumento esegue, in ordine, le seguenti operazioni:

#. **riparazione** delle geometrie non valide (le geometrie vuote o non poligonali vengono ignorate e lasciate
   invariate);
#. **rimozione dei duplicati e delle sovrapposizioni**: ogni area coperta da più poligoni viene assegnata a uno solo di
   essi. Nel caso di una coppia Stab + Instab prevale il layer scelto in *Layer prevalente nelle sovrapposizioni*; tra i
   poligoni di uno stesso layer prevale il poligono **più piccolo** (ad esempio una zona disegnata sopra una zona più
   ampia mantiene la propria forma) oppure, se indicato in *Regola per le sovrapposizioni all'interno di un layer*, il
   poligono **più grande**. I poligoni duplicati o interamente coperti vengono eliminati;
#. **assorbimento dei poligoni piccoli**: le parti con area inferiore all'*Area minima dei poligoni* vengono unite al
   poligono adiacente con il bordo in comune più lungo, anche se appartiene all'altro layer della coppia. Le parti
   piccole senza poligoni adiacenti vengono mantenute oppure, se selezionata l'opzione corrispondente, eliminate;
#. **riempimento dei piccoli vuoti**: i vuoti interamente racchiusi dai poligoni, con area non superiore all'*Area
   massima dei vuoti da riempire*, vengono assegnati al poligono adiacente con il bordo in comune più lungo. I vuoti
   più grandi e quelli aperti verso l'esterno non vengono modificati;
#. **semplificazione** facoltativa (*Tolleranza della semplificazione*): riduce i vertici in eccesso preservando la
   topologia, cioè senza creare nuove sovrapposizioni o nuovi vuoti tra i poligoni. Richiede QGIS 3.36 o successivo con
   GEOS 3.12 o successivo; nelle versioni precedenti l'opzione è disattivata.

Un valore pari a 0 disattiva il passaggio corrispondente. Le aree sono espresse in m², la tolleranza in m.

Facendo clic su **Esegui** l'elaborazione viene avviata in background, senza bloccare QGIS. Al termine la finestra
riporta un riepilogo (elementi letti, geometrie riparate, area sovrapposta risolta, elementi eliminati, poligoni
assorbiti, vuoti riempiti, validità della copertura) e il numero di elementi da modificare e da eliminare per ciascun
layer. **I dati del progetto non vengono ancora modificati**: nella legenda viene aggiunto il gruppo *Anteprima pulizia
topologica dei poligoni*, che contiene:

* un layer *ripulito* per ogni layer elaborato, con lo stesso stile del layer originale;
* il layer **Aree modificate**, che evidenzia le aree aggiunte (in verde) e rimosse (in rosso) da ogni poligono e i
  poligoni eliminati (in grigio).

Dopo aver verificato l'anteprima, il pulsante **Applica al database** scrive le modifiche nel database del progetto.
Prima della scrittura viene creata automaticamente una **copia di backup del database** nella cartella ``db`` del
progetto (``indagini_backup_v<versione>_<data e ora>.sqlite``). Le modifiche vengono scritte in un'unica operazione:
in caso di errore il database non viene modificato. I poligoni modificati mantengono i propri identificativi
(``ID_z``, ``ID_i``, ``ID_gt``) e i propri attributi; i poligoni duplicati o interamente coperti vengono eliminati.
Dopo l'applicazione i layer *ripuliti* dell'anteprima vengono rimossi, mentre il layer *Aree modificate* viene
mantenuto per consultazione.

Il pulsante **Ripristina da backup…** consente di annullare la pulizia: dopo aver selezionato un file di backup, tutti
gli elementi dei layer selezionati vengono sostituiti con quelli contenuti nel backup. Anche in questo caso viene prima
creata una copia di backup del database attuale. Gli altri layer del progetto non vengono modificati.

.. Note:: Prima di eseguire la pulizia occorre **terminare la modifica** dei layer interessati (salvando o annullando
   le modifiche) e **rimuovere eventuali filtri** impostati sui layer. Se i layer vengono modificati dopo l'anteprima,
   l'applicazione viene bloccata ed è necessario eseguire nuovamente la pulizia.

.. tip:: Dopo la pulizia è possibile verificare il risultato con i controlli geometrici del
   :ref:`cruscotto-progetto` (*Poligoni sovrapposti in Stab, Instab, Geotec* e *Sovrapposizioni tra zone stabili e
   instabili*).

La stessa elaborazione è disponibile, per qualsiasi layer poligonale e senza modificare i dati di input, come algoritmo
di Processing (vedi: :ref:`processing-pulizia-topologica`).
