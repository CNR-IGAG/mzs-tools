.. _report-indagini:

Report delle indagini
---------------------

.. |ico_survey_report| image:: ../img/ico_survey_report.png
  :height: 25

Lo strumento |ico_survey_report| **Report indagini**, nel menu *Gestione dati* della toolbar di MzS Tools (disponibile
anche nel menu del plugin), crea un **report in formato pagina web** (file ``.html``) con le indagini di un tipo
(``tipo_ind``) presenti nel database del progetto: tabelle filtrabili, grafici dei parametri e, per le stratigrafie,
alcune elaborazioni utili alla redazione dello studio di MS:

- le **colonne stratigrafiche identiche** (indagini con la stessa sequenza di litologie);
- la scelta di **un solo SMS per Tipo_z** delle zone stabili (``stab_l1``);
- i **parametri geotecnici e geofisici per strato** delle colonne stratigrafiche;
- i **profili di Vs** con la velocità equivalente **Vs,eq** e la **categoria di sottosuolo** secondo le NTC 2018;
- i disegni delle **colonne stratigrafiche SMS** in formato PDF e PNG, uno per ogni Tipo_z.

Lo strumento è disponibile solo con un progetto MzS Tools aperto e aggiornato alla versione corrente del plugin. Il
database delle indagini viene soltanto letto: lo strumento non modifica i dati del progetto.

.. Note:: Lo strumento è disponibile anche come algoritmo di Processing, utilizzabile senza aprire il progetto in QGIS
   (vedi: :ref:`processing-report-indagini`).

Creazione del report
""""""""""""""""""""

.. image:: ../img/report_indagini_finestra.png
  :width: 600
  :align: center

La scheda **Report** della finestra riporta l'elenco dei tipi di indagine presenti nel database (puntuali e lineari),
con la descrizione e il numero di indagini. Le opzioni disponibili sono:

- **Tipo di indagine**: il ``tipo_ind`` delle indagini da inserire nel report. Vengono proposti solo i tipi presenti
  nel database; in modo predefinito viene selezionato ``SMS`` (Stratigrafia zona MS), se presente.
- **Parametro**: il codice di un parametro (ad esempio ``L``, ``VS``, ``SPT``) per limitare il report a quel parametro.
  Se il campo è vuoto vengono considerati tutti i parametri delle indagini.
- **Stessa scala di profondità per tutti i grafici di uno stesso parametro**: se attiva, tutti i grafici di un
  parametro usano la stessa scala delle profondità, utile per confrontare le indagini tra loro; altrimenti la scala
  viene adattata a ciascun grafico.
- **Tolleranza per le colonne stratigrafiche identiche**: lo scarto massimo, da 0 a 5 m, tra le profondità dei
  contatti per considerare identiche due colonne stratigrafiche (vedi: `Colonne stratigrafiche identiche`_).
- **File del report HTML**: in modo predefinito il report viene salvato nella cartella ``Allegati`` del progetto, con
  il nome ``report_indagini_<tipo_ind>_<data>.html``.
- **Esporta le colonne stratigrafiche SMS (PDF + PNG)**: disponibile solo per il tipo ``SMS``; se attiva, i disegni
  delle colonne stratigrafiche vengono salvati nella cartella indicata, in modo predefinito ``Allegati/colonne_sms``
  (vedi: `Disegni delle colonne stratigrafiche`_).

Il pulsante **Crea report** avvia l'elaborazione: al termine la finestra riporta un riepilogo (numero di indagini,
grafici e colonne stratigrafiche, eventuali anomalie rilevate) e il report viene aperto nel browser predefinito.

Il report è un unico file, che contiene anche i grafici e i retini delle litologie: può essere spostato, condiviso e
consultato con qualsiasi browser, anche senza connessione a internet. Ogni tabella ha un campo **Filtra le righe...**
per mostrare solo le righe che contengono il testo inserito; i collegamenti in alto permettono di passare da una
sezione all'altra.

Contenuto del report
""""""""""""""""""""

Il report contiene le sezioni seguenti; le sezioni dedicate alle stratigrafie e alle Vs sono presenti solo quando le
indagini contengono i dati necessari.

- **Riepilogo indagini**: una riga per indagine, con il sito, il Tipo_z della zona stabile in cui ricade, la
  posizione, le profondità, i parametri presenti e la colonna **Controlli**.
- **Colonne stratigrafiche identiche**, **SMS per Tipo_z**, **Parametri per strato**, **Profili Vs e categoria**:
  descritte nei paragrafi seguenti.
- **Dati**: una riga per ogni valore di parametro, con profondità, quote, valori e controlli.
- **Grafici**: un gruppo di grafici per ogni parametro. Il tipo di grafico dipende dal dato:

  - litologie (parametro ``L``): **colonna stratigrafica** colorata, con i retini delle litologie e la base ondulata;
  - parametri numerici con profondità (ad esempio ``VS``, ``SPT``): **profilo a gradini** valore/profondità;
  - valori senza profondità (ad esempio la frequenza ``FR`` delle indagini HVSR): **grafico a barre** con un valore
    per indagine;
  - i parametri con valori non numerici vengono riportati solo nelle tabelle.

- **Legenda litologie**: i codici litologici, con la descrizione, il colore e il retino utilizzati nei grafici.

.. image:: ../img/report_indagini_grafici.png
  :width: 700
  :align: center

Il **Tipo_z** di un'indagine è quello del poligono delle zone stabili (``stab_l1``) in cui ricade il sito (per i siti
lineari, il punto a metà della linea). Le indagini esterne alle zone stabili hanno Tipo_z ``n.d.``; per le indagini che
ricadono su più poligoni con Tipo_z diversi vengono riportati tutti i codici, e il Tipo_z va assegnato a mano.

Controlli sui dati
==================

La colonna **Controlli** delle tabelle *Dati* e *Riepilogo indagini* segnala le anomalie rilevate nei dati, che è
opportuno verificare prima della consegna dello studio:

- profondità mancanti, profondità di base minore o uguale a quella di tetto, spessore incoerente con tetto e base;
- per i parametri a strati (litologie, Vs, Vp): primo strato che non parte da 0, **lacune** e **sovrapposizioni** tra
  strati consecutivi;
- codici litologici non presenti nella legenda;
- indagini senza parametri;
- base dell'ultimo strato diversa dalla profondità dell'indagine.

Colonne stratigrafiche identiche
================================

La sezione raggruppa le indagini con la **stessa sequenza di litologie** e con i contatti tra gli strati che si
discostano al massimo della tolleranza scelta dai contatti della prima indagine del gruppo (il riferimento). Per ogni
indagine vengono riportati il gruppo, lo scarto massimo dal riferimento e la sequenza litologica. I gruppi possono
indicare indagini duplicate o zone con la stessa stratigrafia.

SMS per Tipo_z
==============

Gli Standard MS prevedono una sola stratigrafia ``SMS`` (Stratigrafia zona MS) per ogni Tipo_z delle zone stabili.
La sezione elenca gli SMS raggruppati per Tipo_z e, per i Tipo_z con più SMS, indica quale mantenere e quali sono
**in eccesso**. Viene mantenuto l'SMS che **intercetta il substrato** e, tra questi, il più profondo; se nessun SMS del
Tipo_z intercetta il substrato, viene mantenuto il più profondo.

.. image:: ../img/report_indagini_sms_tipoz.png
  :width: 700
  :align: center

Parametri per strato
====================

Per ogni colonna stratigrafica SMS e per ogni strato, la sezione riporta i parametri di **tutte le indagini** che
ricadono nelle zone stabili con lo stesso Tipo_z: valore minimo, medio e massimo, con la media pesata sulla parte
dell'intervallo di misura compresa nello strato e, per le velocità, la media armonica.

Profili di Vs e categoria di sottosuolo
=======================================

Per ogni Tipo_z, la sezione riporta i profili di Vs delle indagini (ad esempio MASW, ESAC/SPAC, down-hole) che ricadono
nelle zone stabili con quel Tipo_z. Per ogni indagine viene calcolata la velocità equivalente delle onde di taglio
(NTC 2018, par. 3.2.2):

.. math::

   V_{S,eq} = \frac{H}{\sum_{i} h_i / V_{S,i}}

dove :math:`h_i` e :math:`V_{S,i}` sono lo spessore e la velocità dello strato *i*, e *H* è la profondità del
**substrato**, cioè del primo strato con Vs ≥ 800 m/s, se questo si trova entro 30 m dal piano campagna, altrimenti
30 m. Se il profilo si ferma prima di *H*, l'ultimo strato viene esteso fino a *H* e il valore viene segnalato come
**provvisorio**.

La **categoria di sottosuolo** viene assegnata secondo la tab. 3.2.II delle NTC 2018:

.. list-table::
   :header-rows: 1
   :widths: 15 85

   * - Categoria
     - Condizione
   * - A
     - Vs,eq > 800 m/s
   * - B
     - 360 ≤ Vs,eq ≤ 800 m/s
   * - E
     - Vs,eq < 360 m/s e substrato (Vs ≥ 800 m/s) entro 30 m di profondità
   * - C
     - 180 ≤ Vs,eq < 360 m/s
   * - D
     - 100 ≤ Vs,eq < 180 m/s

Per Vs,eq < 100 m/s la categoria non viene assegnata e una nota invita a verificare la presenza di sottosuoli di tipo
S1 o S2, per i quali sono necessarie analisi specifiche.

Per ogni indagine il report riporta gli strati del profilo, con il rapporto h/Vs, e una riga di **riepilogo** con
*H*, Vs,eq, categoria e note. La riga di **sintesi** del Tipo_z riporta la Vs,eq media e la categoria quando le
indagini concordano; se le indagini del Tipo_z hanno categorie diverse, la sintesi riporta le categorie **discordi**,
da verificare. I Tipo_z senza profili di Vs sono evidenziati in rosso (**DATO MANCANTE**).

.. image:: ../img/report_indagini_vs.png
  :width: 700
  :align: center

.. Warning:: La Vs,eq e la categoria di sottosuolo calcolate dal report sono un **supporto** alla verifica dei dati e
   non sostituiscono la valutazione del professionista, che deve considerare la qualità e la rappresentatività dei
   profili disponibili.

Disegni delle colonne stratigrafiche
""""""""""""""""""""""""""""""""""""

Per il tipo di indagine ``SMS``, la scheda **Colonne stratigrafiche SMS** mostra l'anteprima delle colonne
stratigrafiche, una per Tipo_z (l'SMS da mantenere, vedi `SMS per Tipo_z`_), in ordine crescente di Tipo_z. Ogni
colonna riporta il riquadro con il colore del Tipo_z nella legenda della carta delle MOPS, le litologie con i relativi
colori e retini, le profondità dei contatti e la base ondulata. Il pulsante **Aggiorna anteprima** rilegge i dati dal
database.

.. image:: ../img/report_indagini_colonne.png
  :width: 700
  :align: center

Se nella scheda **Report** è attiva l'opzione *Esporta le colonne stratigrafiche SMS (PDF + PNG)*, alla creazione del
report ogni colonna viene salvata nella cartella indicata in un file PDF vettoriale e in un'immagine PNG, denominati
``sms_stratigrafia_mops_<Tipo_z>.pdf`` e ``sms_stratigrafia_mops_<Tipo_z>.png``. I file possono essere utilizzati, ad
esempio, per completare la legenda della carta delle MOPS con le colonne stratigrafiche delle zone stabili.
