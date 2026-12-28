(() => {
  "use strict";

  const flow = globalThis.DownloadFlow;
  const state = {
    source: "youtube", jobId: null, polling: null, working: false,
    language: "en", history: [], queue: [], queueIndex: -1, historyPage: 0, historyInfo: [],
    previewTracks: [], previewSource: "", previewUrl: "", importText: "", importFilename: "",
    searchResults: [], selectedSearch: null,
    lastJobFinished: false, pendingUrl: "", libraryPolling: null, libraryTask: null,
    watchedPlaylists: [], watchlists: null, watchlistsDirty: false, watchlistBusy: false,
    watchlistPolling: null, watchlistPollingBusy: false, watchlistKey: 0,
    playlistInspectorId: "", playlistInspectorSignature: "", playlistGroupOpen: {}, watchlistRowsOpen: {},
    waveformPeaks: [], waveformTrackId: "", waveformRequest: 0,
  };
  const $ = (selector) => document.querySelector(selector);
  const sourceCards = document.querySelectorAll("[data-source]");
  let preferenceSave = Promise.resolve();
  const words = {
    en: {
      missingFiles: "Missing files", updateRepository: "Update repository",
      settingsTitle: "Settings",
      downloadTab: "Download",
      settingsLibrary: "Library",
      settingsDownloads: "Downloads",
      settingsPlaylists: "Playlists",
      settingsMetadata: "Metadata",
      settingsDisplay: "Display",
      settingsConnections: "Connections",
      settingsAbout: "About & updates",
      settingsLanguage: "Language",
      watchlistsHelp: "Add public playlists to monitor. On demand or on a schedule, the app checks for new tracks and saves them inside your music folder, in a subfolder named for each playlist.",
      watchlistUrl: "Playlist link",
      watchlistUrlHelp: "Public YouTube or Spotify playlist, Beatport playlist, or Bandcamp album link.",
      watchlistName: "Playlist name (optional)",
      watchlistFolder: "Subfolder (optional)",
      watchlistFolderHelp: "Leave the subfolder blank to name it from the playlist. New tracks are saved under your default music folder in this subfolder.",
      watchlistInterval: "Automatic check interval (minutes)",
      watchlistIntervalHelp: "Use 0 to check only when you press Check now. Scheduled checks run while the app is open.",
      watchlistRights: "I have the rights or permission to download tracks from these playlists and will follow each service’s terms.",
      addPlaylist: "Add playlist",
      savePlaylists: "Save playlists",
      checkWatchlists: "Check now",
      stopCheck: "Stop check",
      playlistsSaved: "Playlists saved.",
      playlistNeedsUrl: "Paste a playlist link first.",
      watchlistRightsFirst: "Confirm the playlist download rights below, then save and try again.",
      noWatchedPlaylists: "No playlists configured yet. Paste a public playlist link above and choose Add playlist.",
      watchlistNameColumn: "Name",
      watchlistUrlColumn: "Playlist link",
      watchlistFolderColumn: "Subfolder",
      removePlaylist: "Remove",
      checkPlaylist: "Check",
      enablePlaylist: "Enabled",
      watchlistYearFolders: "Year folders",
      organizeByYear: "Move to year folders",
      organizeByYearConfirm: "Move files from this playlist’s inbox folder into YYYY folders at the music library root? Tracks already imported in Rekordbox may need relocation.",
      organizeByYearDone: "Moved {moved} file(s) into year folders: {years}",
      organizeByYearNothing: "No inbox files needed moving.",
      syncRekordbox: "Sync Rekordbox",
      viewSongs: "Songs",
      expandAll: "Expand all",
      collapseAll: "Collapse all",
      playlistSongs: "Songs in playlist",
      songsExisting: "Existing songs",
      songsNew: "Newly added",
      songsDownloading: "Downloading now",
      noPlaylistSongs: "No songs recorded for this playlist yet.",
      noPlaylistSelected: "Choose a playlist to see its songs.",
      newSongBadge: "New",
      sortFirstAdded: "First added",
      sortLastAdded: "Last added",
      sortAz: "A / Z",
      sortZa: "Z / A",
      tagDetails: "Tags",
      rekordboxSyncEnabled: "Update Rekordbox playlists automatically with rbsync",
      rekordboxSyncEnabledHelp: "Runs rbsync after each check to add new tracks to the existing playlist in Rekordbox. Quit Rekordbox before the check so rbsync can write; new tracks must join the Rekordbox collection once first.",
      rbsyncCommand: "rbsync command or path (optional)",
      rbsyncCommandHelp: "Leave blank to find rbsync on PATH. rbsync is a separate open-source tool built on pyrekordbox.",
      rbsyncAllowUntested: "Allow untested Rekordbox versions (rbsync --allow-untested)",
      playlistPendingSave: "Not saved yet",
      playlistNotChecked: "Not checked yet",
      playlistStatusUpToDate: "Up to date",
      playlistStatusUpdated: "Updated",
      playlistStatusPartial: "Partially downloaded",
      playlistStatusFailed: "Failed",
      playlistStatusDownloading: "Downloading…",
      playlistStatusChecking: "Checking…",
      playlistStatusCancelled: "Stopped",
      watchlistTaskIdle: "No check is running.",
      watchlistTaskRunning: "Checking {completed} of {total}: {current}",
      watchlistTaskReady: "Check finished.",
      watchlistTaskCancelled: "Check stopped.",
      watchlistTaskFailed: "Check failed: {error}",
      watchlistTaskResult: "{name}: {status} ({added} added, {downloaded} downloaded, {existing} existing, {failed} failed)",
      watchlistSchedulerOff: "Automatic checks are off (interval 0).",
      watchlistSchedulerOn: "Automatic checks every {minutes} minute(s) while the app is open.",
      watchlistRightsMissing: "Rights confirmation is required before checks can run.",
      watchlistSearch: "Search playlists",
      organizeLibraryByYear: "Move all songs to year folders",
      organizeLibraryByYearHelp: "Finds every audio file not already in a YYYY folder and moves it there with its sidecar and stems. Existing files are never overwritten.",
      organizeLibraryByYearConfirm: "Move every audio file not already in a year folder into YYYY folders? Tracks already imported in Rekordbox may need relocation.",
      saveSettings: "Save settings",
      settingsSaved: "Settings saved.",
      locateFile: "Locate file",
      locateHelp: "Paste the full path of this song’s audio file. Relinking updates history without moving the file.",
      relinkFile: "Relink file",
      relinkedCount: "files relinked",

      showSongInfo: "Show info",
      releaseDate: "Release date",
      downloadDate: "Download date",
      albumInfo: "Album",
      durationInfo: "Duration",
      sourceInfo: "Source",
      pathInfo: "File path",
      unknownInfo: "Not available",

      missingTag: "Missing",
      needsReview: "Needs review",
      readyTags: "Ready",
      actions: "Actions",
      editTags: "View / edit tags",
      findMetadata: "Find missing metadata",
      exportPlaylist: "Export DJ playlist",
      sourceFile: "File tags",
      sourceManual: "Manual",
      sourceAudio: "Audio analysis · estimate",
      rescanLibrary: "Rescan library",
      songsLabel: "songs",
      sourceLink: "Source",
      chooseProposals: "Select the proposed fields you want to save.",
      tagsSavedCount: "songs updated. Existing values were preserved.",
      noProposals: "No safe suggestions found. Expand No suggestion available to see which fields remain unresolved. Existing BPM/key values are preserved; local analysis does not supply genre.",
      sourceIndex: "Library index · review",
      taskFinished: "Finished",
      noRemainingMetadata: "No remaining metadata suggestions.",
      unresolvedMetadata: "No suggestion available",
      "catalog-unavailable": "no catalog match; MusicBrainz unavailable",
      "no-catalog-match": "no matching catalog value found",
      "no-audio-estimate": "no reliable local audio estimate",
      "no-identity": "no usable name found in the file or library index",
      inboxFolder: "Download inbox subfolder",
      inboxHelp: "New downloads go here inside your music library. Existing songs are checked across the entire library.",
      libraryTitle: "Music library",
      viewInbox: "Download inbox",
      volume: "Volume",
      nowPlaying: "Now playing",
      noSong: "Choose a song to play",
      previousTrack: "Previous track",
      nextTrack: "Next track",
      playbackPosition: "Playback position",
      chooseDownloadedSong: "Select a downloaded song",
      stopPlayer: "Stop playback",
      cancelTask: "Cancel task",
      applyMetadata: "Save selected missing fields",
      selectAllMetadata: "Select all proposed fields",
      lookupErrors: "Lookup details",
      repairHelp: "Beatport → Apple → optional Last.fm → MusicBrainz → filename hints. Local analysis estimates BPM/key. Review suggestions before saving; generic Music can be replaced.",
      genreSources: "Genre sources", genreSourcesHelp: "Beatport and Apple search work without an API key. Last.fm is optional; its key is used for this session only.",
      lastfmKey: "Last.fm API key (optional)", catalogGenre: "catalog genre", filenameHint: "Filename hint · review", genericGenre: "Generic · needs review",
      closeTags: "Close editor",
      playError: "This audio file could not be played in the browser.",

      historySearch: "Search songs, artists or filenames", historyView: "Show",
      historyActive: "Active", historyArchived: "Archived", historyAll: "All songs",
      archiveSong: "Archive", restoreSong: "Restore", archivePage: "Archive this page",
      historyPrev: "Previous", historyNext: "Next", historyEmpty: "No matching songs. Try another search or choose All songs.",
      archiveHelp: "Archive hides songs from the active list. Choose Archived or All songs to search and restore them. Music files stay in place.",
      updates: "Check for updates", quit: "Quit", eyebrow: "Your music, neatly collected",
      hero: "From link to library, without the fuss.",
      lede: "Paste a music link or load a song list. The app creates consistent audio files in the music folder you choose.",
      pickSource: "Pick your source", whatAdd: "What would you like to add?",
      youtubeHelp: "A song or a playlist link", metadataHelp: "Public track or playlist metadata",
      songList: "Song list", textHelp: "A .txt file, one song per line", pasteLink: "Paste the link",
      searchSongs: "Search", searchHelp: "Type a song and artist, then pick a result",
      searchStep: "Search for a song", searchButton: "Search YouTube", searching: "Searching…",
      searchHint: "Fill in artist, title, or both, then choose the matching YouTube video.",
      searchResults: "Choose a result", searchFirst: "Search YouTube and choose a result first.",
      searchNeedQuery: "Enter a song title or artist to search.",
      searchSummary: "{total} videos · pick one to download",
      linkContains: "This link contains", singleItem: "One song or video", playlist: "A playlist",
      youtubeSignIn: "Only if YouTube asks you to sign in",
      youtubeSignInHelp: "Choose the browser where you are already signed in to YouTube. Its cookies stay on this computer and are only read to complete this download.",
      signedBrowser: "Signed-in browser",
      addList: "Add your song list", textOrPaste: "Text file or pasted songs", chooseText: "Choose .txt file",
      saveLibrary: "Save to your library", musicFolder: "Music library folder", chooseFolder: "Choose folder…",
      saveDefault: "Save as default", folderHelp: "Use the folder picker; your default is stored only on this computer.",
      audioOptions: "Audio format & Rekordbox options", audioFormat: "Audio format",
      playlistName: "Playlist name", losslessWarning: "FLAC/WAV do not restore quality already lost at the source. MP3 is the safest choice for older Pioneer hardware.",
      singleFolderOption: "Save playlist in a single folder",
      singleFolderPath: "Folder inside your music library (optional)",
      singleFolderHelp: "For playlist links, all tracks and the playlist file go into this one folder. Leave blank to use the download inbox; uncheck to follow the year folder settings.",
      stopDownload: "Stop download",
      rekordboxPlaylist: "Create Rekordbox (.m3u8) and Serato (.m3u) playlists",
      yearFolders: "Save in year folders (2026)",
      yearFoldersHelp: "Files go into YYYY folders at the music library root, from the track’s Spotify, Beatport, Bandcamp, Shazam, or YouTube date. If the provider has no date, this year is used. Playlists go in the library’s _playlists folder.",
      yearMonthFolders: "Save in year/month folders (2026/09)",
      yearMonthFoldersHelp: "Files go under the inbox’s YYYY/MM folders from the track’s Spotify, Beatport, Bandcamp, Shazam, or YouTube date. If the provider has no date, today’s date is used. The playlist stays with the tracks when they share a month; otherwise it goes in today’s folder.",
      extractSuggestedStems: "Extract suggested vocal/drums WAVs for Rekordbox",
      extractStemsHelp: "Only parts the hint marks useful. Rekordbox imports those WAVs as normal tracks (USB/third deck). Native STEMS still run on the mixed file in Performance mode. Needs the optional Demucs tool.",
      rekordboxTagsHelp: "Rekordbox reads Genre, BPM, Key, Year, Grouping, and Comments from the MP3 on import. Key is stored as Am / F# so Rekordbox can display Camelot. Analysis replaces BPM; turn off Key analysis to keep the catalog key. My Tags and colour labels stay inside Rekordbox.",
      rights: "I have the rights or permission to download these tracks and will follow the source service’s terms.",
      download: "Download to my library", downloading: "Download in progress…",
      libraryHistory: "Library & history", previousDownloads: "Previous downloads",
      compareFolder: "Compare folder", historyHelp: "Rescan imports existing music and reads its tags. Missing metadata is flagged for review; audio files stay in place.",
      noHistory: "No downloads recorded yet.", play: "Play", missing: "File missing", existing: "Already existed",
      downloaded: "Downloaded", chooseFolderFirst: "Choose a music folder first.",
      folderSaved: "Default music folder saved on this computer.", folderCancelled: "No folder was selected.",
      permission: "Please confirm you have permission to download these tracks.",
      working: "Working", finished: "Finished", attention: "Needs attention",
      building: "Building your library", ready: "Your library is ready", needsAttention: "Download needs attention",
      scanResult: "{total} audio files: {tracked} in download history, {untracked} other library files.",
      youtubeLabel: "YouTube link", spotifyLabel: "Spotify track or playlist link",
      beatportLabel: "Beatport track or playlist link",
      bandcampLabel: "Bandcamp album or track link",
      shazamLabel: "Shazam song link",
      youtubeHint: "Choose “Playlist” below if the link contains more than one song.",
      metadataHint: "We read the public song names, then search YouTube for matching audio.",
      noFile: "No file chosen", textSearchHelp: "The app searches YouTube for each song and writes it in your selected format.",
      simpleDesign: "Simple by design", simpleOne: "Pick where your song names come from.",
      simpleTwo: "Paste a link, or choose a plain text list.", simpleThree: "Watch the progress while files land in your music folder.",
      aboutSources: "About sources", aboutSourcesHelp: "Spotify, Beatport, Bandcamp, and Shazam provide public song metadata; matching audio is searched on YouTube.",
      downloadStatus: "Download status", preparingTitle: "Getting things ready", preparing: "Preparing",
      preparingHelp: "Your download is being prepared.", showDetails: "Show download details",
      pause: "Pause", resume: "Resume", stop: "Stop", paused: "Paused", stopped: "Stopped",
      pausedTitle: "Download paused", stoppedTitle: "Download stopped",
      checkingUpdates: "Checking for updates…", checkingGithub: "Looking at the GitHub source.",
      openReleases: "Open GitHub Releases", close: "Close", installUpdate: "Install update",
      spotifyNoLogin: "No login, Premium, or app key required",
      spotifyPublicHelp: "The app reads track names from Spotify’s public page. Private playlists are unavailable; Spotify may limit very large public pages to 100 tracks.",
      importExporter: "Or import exporter TXT/CSV", previewTracks: "Preview tracks",
      chooseTextCsv: "Choose TXT/CSV file", previewTitle: "Check tracks before downloading",
      toggleAll: "Toggle all", previewHelp: "Edit artist/title if needed. Camelot, FX, and stem hints come from Beatport or the title. Existing files are highlighted and will not be downloaded twice.",
      previewSummary: "{total} tracks · {existing} already in your library", artist: "Artist",
      title: "Title", previewFirst: "Preview the playlist before downloading.",
      alreadyDownloading: "A download is already in progress.",
      queuedNext: "This playlist will start when the current download finishes.",
      readingTracks: "Reading track list…",
    },
    it: {
      missingFiles: "File mancanti", updateRepository: "Repository aggiornamenti",
      settingsTitle: "Impostazioni",
      downloadTab: "Download",
      settingsLibrary: "Libreria",
      settingsDownloads: "Download",
      settingsPlaylists: "Playlist",
      settingsMetadata: "Metadati",
      settingsDisplay: "Visualizzazione",
      settingsConnections: "Connessioni",
      settingsAbout: "Informazioni e aggiornamenti",
      settingsLanguage: "Lingua",
      watchlistsHelp: "Aggiungi playlist pubbliche da controllare. Su richiesta o in programma, l’app cerca nuovi brani e li salva nella cartella musicale, in una sottocartella dedicata a ogni playlist.",
      watchlistUrl: "Link playlist",
      watchlistUrlHelp: "Playlist pubblica YouTube o Spotify, playlist Beatport o album Bandcamp.",
      watchlistName: "Nome playlist (opzionale)",
      watchlistFolder: "Sottocartella (opzionale)",
      watchlistFolderHelp: "Lascia vuota la sottocartella per usare il nome della playlist. I nuovi brani vengono salvati nella cartella musicale predefinita, in questa sottocartella.",
      watchlistInterval: "Intervallo controllo automatico (minuti)",
      watchlistIntervalHelp: "Usa 0 per controllare solo premendo Controlla ora. I controlli programmati partono mentre l’app è aperta.",
      watchlistRights: "Possiedo i diritti o il permesso per scaricare i brani di queste playlist e rispetterò i termini di ogni servizio.",
      addPlaylist: "Aggiungi playlist",
      savePlaylists: "Salva playlist",
      checkWatchlists: "Controlla ora",
      stopCheck: "Interrompi controllo",
      playlistsSaved: "Playlist salvate.",
      playlistNeedsUrl: "Incolla prima un link a una playlist.",
      watchlistRightsFirst: "Conferma i diritti di download delle playlist qui sotto, poi salva e riprova.",
      noWatchedPlaylists: "Nessuna playlist configurata. Incolla un link pubblico qui sopra e scegli Aggiungi playlist.",
      watchlistNameColumn: "Nome",
      watchlistUrlColumn: "Link playlist",
      watchlistFolderColumn: "Sottocartella",
      removePlaylist: "Rimuovi",
      checkPlaylist: "Controlla",
      enablePlaylist: "Attiva",
      watchlistYearFolders: "Cartelle anno",
      organizeByYear: "Sposta in cartelle anno",
      organizeByYearConfirm: "Spostare i file dalla cartella nuovi download di questa playlist nelle cartelle AAAA nella radice della libreria? I brani già importati in Rekordbox potrebbero richiedere una rilocazione.",
      organizeByYearDone: "Spostati {moved} file nelle cartelle anno: {years}",
      organizeByYearNothing: "Nessun file da spostare nella cartella nuovi download.",
      syncRekordbox: "Sincronizza Rekordbox",
      viewSongs: "Brani",
      expandAll: "Espandi tutto",
      collapseAll: "Comprimi tutto",
      playlistSongs: "Brani nella playlist",
      songsExisting: "Brani esistenti",
      songsNew: "Aggiunti di recente",
      songsDownloading: "In download",
      noPlaylistSongs: "Nessun brano registrato per questa playlist.",
      noPlaylistSelected: "Scegli una playlist per vedere i suoi brani.",
      newSongBadge: "Nuovo",
      sortFirstAdded: "Primi aggiunti",
      sortLastAdded: "Ultimi aggiunti",
      sortAz: "A / Z",
      sortZa: "Z / A",
      tagDetails: "Tag",
      rekordboxSyncEnabled: "Aggiorna automaticamente le playlist Rekordbox con rbsync",
      rekordboxSyncEnabledHelp: "Esegue rbsync dopo ogni controllo per aggiungere i nuovi brani alla playlist esistente in Rekordbox. Chiudi Rekordbox prima del controllo; i nuovi brani devono entrare una volta nella collezione Rekordbox.",
      rbsyncCommand: "Comando o percorso rbsync (opzionale)",
      rbsyncCommandHelp: "Lascia vuoto per trovare rbsync nel PATH. rbsync è uno strumento open source separato basato su pyrekordbox.",
      rbsyncAllowUntested: "Consenti versioni Rekordbox non verificate (rbsync --allow-untested)",
      playlistPendingSave: "Non ancora salvata",
      playlistNotChecked: "Non ancora controllata",
      playlistStatusUpToDate: "Aggiornata",
      playlistStatusUpdated: "Aggiornata",
      playlistStatusPartial: "Scaricata in parte",
      playlistStatusFailed: "Errore",
      playlistStatusDownloading: "Download…",
      playlistStatusChecking: "Controllo…",
      playlistStatusCancelled: "Interrotta",
      watchlistTaskIdle: "Nessun controllo in corso.",
      watchlistTaskRunning: "Controllo {completed} di {total}: {current}",
      watchlistTaskReady: "Controllo terminato.",
      watchlistTaskCancelled: "Controllo interrotto.",
      watchlistTaskFailed: "Controllo non riuscito: {error}",
      watchlistTaskResult: "{name}: {status} ({added} aggiunti, {downloaded} scaricati, {existing} già presenti, {failed} non riusciti)",
      watchlistSchedulerOff: "Controlli automatici disattivati (intervallo 0).",
      watchlistSchedulerOn: "Controlli automatici ogni {minutes} minuto/i mentre l’app è aperta.",
      watchlistRightsMissing: "Serve la conferma dei diritti prima di avviare i controlli.",
      watchlistSearch: "Cerca playlist",
      organizeLibraryByYear: "Sposta tutti i brani nelle cartelle anno",
      organizeLibraryByYearHelp: "Trova ogni file audio non ancora in una cartella AAAA e lo sposta lì con sidecar e stem. I file esistenti non vengono sovrascritti.",
      organizeLibraryByYearConfirm: "Spostare tutti i file audio non ancora in una cartella anno nelle cartelle AAAA? I brani già importati in Rekordbox potrebbero richiedere una rilocazione.",
      saveSettings: "Salva impostazioni",
      settingsSaved: "Impostazioni salvate.",
      locateFile: "Trova file",
      locateHelp: "Incolla il percorso completo del file audio. Il collegamento aggiorna la cronologia senza spostare il file.",
      relinkFile: "Collega file",
      relinkedCount: "file ricollegati",

      showSongInfo: "Mostra informazioni",
      releaseDate: "Data di pubblicazione",
      downloadDate: "Data di download",
      albumInfo: "Album",
      durationInfo: "Durata",
      sourceInfo: "Sorgente",
      pathInfo: "Percorso file",
      unknownInfo: "Non disponibile",

      missingTag: "Mancante",
      needsReview: "Da controllare",
      readyTags: "Completo",
      actions: "Azioni",
      editTags: "Visualizza / modifica tag",
      findMetadata: "Trova metadati mancanti",
      exportPlaylist: "Esporta playlist DJ",
      sourceFile: "Tag del file",
      sourceManual: "Manuale",
      sourceAudio: "Analisi audio · stima",
      rescanLibrary: "Scansiona libreria",
      songsLabel: "brani",
      sourceLink: "Fonte",
      chooseProposals: "Seleziona i campi proposti da salvare.",
      tagsSavedCount: "brani aggiornati. Valori esistenti preservati.",
      noProposals: "Nessun suggerimento sicuro. Apri Nessun suggerimento disponibile per vedere i campi irrisolti. BPM e tonalità esistenti sono preservati; l’analisi locale non fornisce il genere.",
      sourceIndex: "Indice libreria · da verificare",
      taskFinished: "Terminato",
      noRemainingMetadata: "Nessun suggerimento rimanente.",
      unresolvedMetadata: "Nessun suggerimento disponibile",
      "catalog-unavailable": "nessuna corrispondenza; MusicBrainz non disponibile",
      "no-catalog-match": "nessun valore trovato nel catalogo",
      "no-audio-estimate": "nessuna stima audio locale affidabile",
      "no-identity": "nessun nome utilizzabile nel file o nell’indice",
      inboxFolder: "Sottocartella nuovi download",
      inboxHelp: "I nuovi download vanno qui nella libreria musicale. Il controllo duplicati include tutta la libreria.",
      libraryTitle: "Libreria musicale",
      viewInbox: "Nuovi download",
      volume: "Volume",
      nowPlaying: "In riproduzione",
      noSong: "Scegli un brano da ascoltare",
      previousTrack: "Brano precedente",
      nextTrack: "Brano successivo",
      playbackPosition: "Posizione di riproduzione",
      chooseDownloadedSong: "Scegli un brano scaricato",
      stopPlayer: "Ferma riproduzione",
      cancelTask: "Annulla attività",
      applyMetadata: "Salva campi mancanti selezionati",
      selectAllMetadata: "Seleziona tutti i campi proposti",
      lookupErrors: "Dettagli ricerche",
      repairHelp: "Beatport → Apple → Last.fm opzionale → MusicBrainz → suggerimenti dal nome file. Analisi locale per BPM/tonalità. Verifica prima di salvare; Music generico può essere sostituito.",
      genreSources: "Fonti genere", genreSourcesHelp: "Beatport e Apple non richiedono chiavi API. Last.fm è opzionale; la chiave è usata solo per questa sessione.",
      lastfmKey: "Chiave API Last.fm (opzionale)", catalogGenre: "genere catalogo", filenameHint: "Suggerimento nome file · verifica", genericGenre: "Generico · da controllare",
      closeTags: "Chiudi editor",
      playError: "Il browser non riesce a riprodurre questo file audio.",

      historySearch: "Cerca brani, artisti o nomi file", historyView: "Mostra",
      historyActive: "Attivi", historyArchived: "Archiviati", historyAll: "Tutti i brani",
      archiveSong: "Archivia", restoreSong: "Ripristina", archivePage: "Archivia questa pagina",
      historyPrev: "Precedente", historyNext: "Successiva", historyEmpty: "Nessun brano trovato. Cambia ricerca o scegli Tutti i brani.",
      archiveHelp: "Archivia nasconde i brani dalla lista attiva. Scegli Archiviati o Tutti i brani per cercarli e ripristinarli. I file musicali restano al loro posto.",
      updates: "Controlla aggiornamenti", quit: "Esci", eyebrow: "La tua musica, raccolta con ordine",
      hero: "Dal link alla libreria, senza complicazioni.",
      lede: "Incolla un link musicale o carica una lista. L’app crea file audio uniformi nella cartella scelta.",
      pickSource: "Scegli la sorgente", whatAdd: "Cosa vuoi aggiungere?",
      youtubeHelp: "Link a un brano o playlist", metadataHelp: "Metadati di brano o playlist pubblica",
      songList: "Lista brani", textHelp: "File .txt, un brano per riga", pasteLink: "Incolla il link",
      searchSongs: "Cerca", searchHelp: "Scrivi brano e artista, poi scegli un risultato",
      searchStep: "Cerca un brano", searchButton: "Cerca su YouTube", searching: "Ricerca…",
      searchHint: "Inserisci artista, titolo o entrambi, poi scegli il video YouTube corrispondente.",
      searchResults: "Scegli un risultato", searchFirst: "Cerca su YouTube e scegli prima un risultato.",
      searchNeedQuery: "Inserisci un titolo o un artista da cercare.",
      searchSummary: "{total} video · scegline uno da scaricare",
      linkContains: "Questo link contiene", singleItem: "Un brano o video", playlist: "Una playlist",
      youtubeSignIn: "Solo se YouTube richiede l’accesso",
      youtubeSignInHelp: "Scegli il browser in cui hai già effettuato l’accesso a YouTube. I cookie restano su questo computer e vengono letti solo per completare il download.",
      signedBrowser: "Browser con accesso",
      addList: "Aggiungi la lista brani", textOrPaste: "File di testo o brani incollati", chooseText: "Scegli file .txt",
      saveLibrary: "Salva nella libreria", musicFolder: "Cartella musica", chooseFolder: "Scegli cartella…",
      saveDefault: "Salva predefinita", folderHelp: "Usa il selettore; la cartella predefinita viene salvata solo su questo computer.",
      audioOptions: "Formato audio e opzioni Rekordbox", audioFormat: "Formato audio",
      playlistName: "Nome playlist", losslessWarning: "FLAC/WAV non recuperano qualità già persa alla sorgente. MP3 è la scelta più compatibile con hardware Pioneer meno recente.",
      singleFolderOption: "Salva la playlist in un’unica cartella",
      singleFolderPath: "Cartella nella libreria musicale (opzionale)",
      singleFolderHelp: "Per i link playlist, tutti i brani e il file playlist vanno in questa unica cartella. Lascia vuoto per usare la cartella nuovi download; deseleziona per usare le impostazioni delle cartelle anno.",
      stopDownload: "Interrompi download",
      rekordboxPlaylist: "Crea playlist Rekordbox (.m3u8) e Serato (.m3u)",
      yearFolders: "Salva in cartelle anno (2026)",
      yearFoldersHelp: "I file vanno in cartelle AAAA nella radice della libreria musicale, dalla data Spotify, Beatport, Bandcamp, Shazam o YouTube del brano. Se la sorgente non ha una data, si usa l’anno corrente. Le playlist vanno nella cartella _playlists della libreria.",
      yearMonthFolders: "Salva in cartelle anno/mese (2026/09)",
      yearMonthFoldersHelp: "I file vanno in AAAA/MM dentro la cartella nuovi download, dalla data Spotify, Beatport, Bandcamp, Shazam o YouTube del brano. Se la sorgente non ha una data, si usa quella di oggi. La playlist resta con i brani se condividono lo stesso mese; altrimenti va nella cartella di oggi.",
      extractSuggestedStems: "Estrai WAV vocal/drums suggeriti per Rekordbox",
      extractStemsHelp: "Solo le parti che il suggerimento indica come utili. Rekordbox importa quei WAV come brani normali (USB o terzo deck). Gli STEMS nativi restano sul file misto in Performance. Serve lo strumento opzionale Demucs.",
      rekordboxTagsHelp: "Rekordbox legge Genere, BPM, Tonalità, Anno, Raggruppamento e Commenti dall’MP3 all’importazione. La tonalità è salvata come Am / F# così Rekordbox può mostrarla in Camelot. L’analisi sostituisce il BPM; disattiva l’analisi della tonalità per tenere quella del catalogo. I My Tag e i colori restano dentro Rekordbox.",
      rights: "Possiedo i diritti o il permesso per scaricare questi brani e rispetterò i termini del servizio sorgente.",
      download: "Scarica nella libreria", downloading: "Download in corso…",
      libraryHistory: "Libreria e cronologia", previousDownloads: "Download precedenti",
      compareFolder: "Confronta cartella", historyHelp: "La scansione importa la musica esistente e legge i tag. I metadati mancanti sono segnalati; i file restano al loro posto.",
      noHistory: "Nessun download registrato.", play: "Riproduci", missing: "File mancante", existing: "Già presente",
      downloaded: "Scaricato", chooseFolderFirst: "Scegli prima una cartella per la musica.",
      folderSaved: "Cartella musicale predefinita salvata su questo computer.", folderCancelled: "Nessuna cartella selezionata.",
      permission: "Conferma di avere il permesso per scaricare questi brani.",
      working: "In corso", finished: "Completato", attention: "Attenzione",
      building: "Creazione della libreria", ready: "La libreria è pronta", needsAttention: "Il download richiede attenzione",
      scanResult: "{total} file audio: {tracked} nella cronologia, {untracked} altri file della libreria.",
      youtubeLabel: "Link YouTube", spotifyLabel: "Link a brano o playlist Spotify",
      beatportLabel: "Link a brano o playlist Beatport",
      bandcampLabel: "Link a album o brano Bandcamp",
      shazamLabel: "Link a un brano Shazam",
      youtubeHint: "Scegli “Playlist” qui sotto se il link contiene più brani.",
      metadataHint: "Leggiamo i nomi pubblici dei brani e cerchiamo l’audio corrispondente su YouTube.",
      noFile: "Nessun file scelto", textSearchHelp: "L’app cerca ogni brano su YouTube e lo salva nel formato selezionato.",
      simpleDesign: "Semplice per scelta", simpleOne: "Scegli da dove provengono i nomi dei brani.",
      simpleTwo: "Incolla un link o scegli una lista di testo.", simpleThree: "Segui l’avanzamento mentre i file arrivano nella cartella musicale.",
      aboutSources: "Informazioni sulle sorgenti", aboutSourcesHelp: "Spotify, Beatport, Bandcamp e Shazam forniscono metadati pubblici; l’audio corrispondente viene cercato su YouTube.",
      downloadStatus: "Stato download", preparingTitle: "Preparazione in corso", preparing: "Preparazione",
      preparingHelp: "Il download è in preparazione.", showDetails: "Mostra dettagli download",
      pause: "Pausa", resume: "Riprendi", stop: "Interrompi", paused: "In pausa", stopped: "Interrotto",
      pausedTitle: "Download in pausa", stoppedTitle: "Download interrotto",
      checkingUpdates: "Controllo aggiornamenti…", checkingGithub: "Controllo della sorgente GitHub.",
      openReleases: "Apri GitHub Releases", close: "Chiudi", installUpdate: "Installa aggiornamento",
      spotifyNoLogin: "Non servono accesso, Premium o chiavi app",
      spotifyPublicHelp: "L’app legge i nomi dei brani dalla pagina pubblica di Spotify. Le playlist private non sono disponibili; Spotify può limitare le pagine molto grandi a 100 brani.",
      importExporter: "Oppure importa TXT/CSV da un exporter", previewTracks: "Anteprima brani",
      chooseTextCsv: "Scegli file TXT/CSV", previewTitle: "Controlla i brani prima del download",
      toggleAll: "Seleziona/deseleziona tutti", previewHelp: "Correggi artista o titolo se necessario. Camelot, FX e stem arrivano da Beatport o dal titolo. I file esistenti sono evidenziati e non verranno scaricati due volte.",
      previewSummary: "{total} brani · {existing} già nella libreria", artist: "Artista",
      title: "Titolo", previewFirst: "Visualizza l’anteprima della playlist prima del download.",
      alreadyDownloading: "Un download è già in corso.",
      queuedNext: "Questa playlist partirà al termine del download in corso.",
      readingTracks: "Lettura elenco brani…",
    },
  };

  const t = (key) => words[state.language][key] || words.en[key] || key;

  async function request(url, options = {}) {
    const response = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || "Something went wrong.");
    return body;
  }

  function message(text, kind = "") {
    const node = $("#message");
    if ($("#settings-dialog")?.open) $("#settings-status").textContent = text;
    node.textContent = text;
    node.className = `message is-visible ${kind}`;
    window.setTimeout(() => {
      if (node.textContent === text) node.className = "message";
    }, 6000);
  }

  function applyLanguage(language) {
    state.language = language === "it" ? "it" : "en";
    document.documentElement.lang = state.language;
    $("#language-select").value = state.language;
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      node.textContent = t(node.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
      node.placeholder = t(node.dataset.i18nPlaceholder);
    });
    document.querySelectorAll("[data-i18n-title]").forEach((node) => {
      const text = t(node.dataset.i18nTitle);
      node.title = text;
      node.setAttribute("aria-label", text);
    });
    setSource(state.source);
    setWorking(state.working);
    renderHistory();
    renderWatchlists();
    if (state.previewTracks.length) renderPreview();
    if (state.searchResults.length) renderSearchResults();
    const currentTrack = state.queue[state.queueIndex];
    if (state.waveformTrackId && currentTrack) {
      $("#player-title").textContent = currentTrack.label;
      $("#player-title").title = currentTrack.label;
      setPlayerPlaybackState(!$("#audio-player").paused);
    }
  }

  function setSource(source) {
    state.source = source;
    sourceCards.forEach((card) => card.classList.toggle("is-selected", card.dataset.source === source));
    const isText = source === "text";
    const isSearch = source === "search";
    $("#url-section").classList.toggle("hidden", isText || isSearch);
    $("#text-section").classList.toggle("hidden", !isText);
    $("#search-section").classList.toggle("hidden", !isSearch);
    if (!isText && !isSearch) {
      $("#url-label").textContent = t(`${source}Label`);
      const placeholders = {
        youtube: "https://www.youtube.com/watch?v=…",
        spotify: "https://open.spotify.com/…",
        beatport: "https://www.beatport.com/…",
        bandcamp: "https://artist.bandcamp.com/album/…",
        shazam: "https://www.shazam.com/song/…",
      };
      $("#source-url").placeholder = placeholders[source] || placeholders.youtube;
      $("#url-helper").textContent = t(source === "youtube" ? "youtubeHint" : "metadataHint");
    }
    $("#search-artist").placeholder = t("artist");
    $("#search-title").placeholder = t("title");
    $("#download-type-section").classList.toggle("hidden", source !== "youtube");
    $("#spotify-public-import").classList.toggle("hidden", source !== "spotify");
    $("#preview-url-button").classList.toggle(
      "hidden",
      source !== "spotify" && source !== "beatport" && source !== "bandcamp" && source !== "shazam"
    );
    $("#track-preview").classList.toggle(
      "hidden", !state.previewTracks.length || state.previewSource !== source
    );
    $("#search-results-panel").classList.toggle(
      "hidden", !isSearch || !state.searchResults.length
    );
    updatePlaylistFolderOption();
  }

  function setWorking(working) {
    state.working = working;
    $("#download-button").disabled = working;
    $("#download-button").textContent = t(working ? "downloading" : "download");
    $("#stop-download-main").classList.toggle("hidden", !working);
  }

  function readSongFile(event) {
    const file = event.target.files[0];
    $("#file-name").textContent = file ? file.name : "No file chosen";
    if (!file) return;
    if (file.size > 1_000_000) return message("Please choose a text file smaller than 1 MB.", "error");
    const reader = new FileReader();
    reader.onload = () => {
      $("#song-list").value = String(reader.result || "");
      state.importFilename = file.name;
      previewTracks("text", $("#song-list").value, file.name);
    };
    reader.onerror = () => message("That text file could not be read.", "error");
    reader.readAsText(file);
  }

  function readSpotifyImport(event) {
    const file = event.target.files[0];
    $("#spotify-import-name").textContent = file ? file.name : t("noFile");
    if (!file) return;
    if (file.size > 1_000_000) return message("Please choose a TXT/CSV file smaller than 1 MB.", "error");
    const reader = new FileReader();
    reader.onload = () => {
      state.importText = String(reader.result || "");
      state.importFilename = file.name;
      previewTracks("spotify-import", state.importText, file.name);
    };
    reader.onerror = () => message("That exporter file could not be read.", "error");
    reader.readAsText(file);
  }

  async function previewTracks(mode, content = "", filename = "") {
    const source = mode === "spotify-import" ? "text" : mode;
    const button = mode === "text" ? $("#preview-text-button") : $("#preview-url-button");
    button.disabled = true;
    button.textContent = t("readingTracks");
    try {
      const { preview } = await request("/api/preview", {
        method: "POST",
        body: JSON.stringify({
          source,
          url: $("#source-url").value.trim(),
          tracks: content || $("#song-list").value,
          filename,
          output_dir: $("#output-directory").value,
        }),
      });
      state.previewSource = mode === "spotify-import" ? "spotify" : mode;
      state.previewUrl = mode === "text" || mode === "spotify-import"
        ? filename
        : $("#source-url").value.trim();
      state.previewTracks = preview.tracks;
      renderPreview();
    } catch (error) {
      message(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = t("previewTracks");
    }
  }

  function renderPreview() {
    const panel = $("#track-preview");
    const list = $("#preview-list");
    list.replaceChildren();
    const existing = state.previewTracks.filter((track) => track.existing).length;
    $("#preview-summary").textContent = t("previewSummary")
      .replace("{total}", state.previewTracks.length)
      .replace("{existing}", existing);
    state.previewTracks.forEach((track, index) => {
      const row = document.createElement("div");
      row.className = "preview-row";
      const included = document.createElement("input");
      included.type = "checkbox";
      included.checked = track.included !== false;
      included.addEventListener("change", () => { track.included = included.checked; });
      const artist = document.createElement("input");
      artist.type = "text";
      artist.value = track.artist;
      artist.placeholder = t("artist");
      artist.setAttribute("aria-label", `${t("artist")} ${index + 1}`);
      artist.addEventListener("input", () => { track.artist = artist.value; });
      const title = document.createElement("input");
      title.type = "text";
      title.value = track.title;
      title.placeholder = t("title");
      title.setAttribute("aria-label", `${t("title")} ${index + 1}`);
      title.addEventListener("input", () => { track.title = title.value; });
      row.append(included, artist, title);
      if (track.existing) {
        const chip = document.createElement("span");
        chip.className = "existing-chip";
        chip.textContent = t("existing");
        row.appendChild(chip);
      }
      if (track.dj_hint) {
        const hint = document.createElement("div");
        hint.className = "dj-hint";
        hint.textContent = track.dj_hint;
        row.appendChild(hint);
      }
      list.appendChild(row);
    });
    panel.classList.toggle("hidden", state.previewSource !== state.source);
  }

  function invalidatePreview() {
    state.previewTracks = [];
    state.previewSource = "";
    state.previewUrl = "";
    $("#track-preview").classList.add("hidden");
  }

  function updatePlaylistFolderOption() {
    const supportsPlaylist = ["youtube", "spotify", "beatport", "bandcamp"].includes(state.source);
    $("#playlist-folder-section").classList.toggle("hidden", !supportsPlaylist);
    $("#single-folder-fields").classList.toggle(
      "hidden", !supportsPlaylist || !$("#single-folder").checked
    );
  }

  function applyPastedUrl(url) {
    const detected = flow.detectSourceFromUrl(url);
    if (detected && detected !== state.source) setSource(detected);
    if (detected === "youtube" && flow.isYoutubePlaylistUrl(url)) {
      $("#download-type").value = "playlist";
    }
    updatePlaylistFolderOption();
  }

  function queueOrStartPastedUrl(url) {
    if (!url || !flow.detectSourceFromUrl(url)) return;
    applyPastedUrl(url);
    if (state.source === "text" || state.source === "search") return;
    if (state.working) {
      state.pendingUrl = url;
      message(t("queuedNext"));
      return;
    }
    if (flow.shouldStartAfterPaste({
      working: state.working,
      lastJobFinished: state.lastJobFinished,
      outputDir: $("#output-directory").value.trim(),
      rightsConfirmed: $("#rights-confirmed").checked,
    })) {
      startDownload();
    }
  }

  function invalidateSearch() {
    state.searchResults = [];
    state.selectedSearch = null;
    $("#search-results-panel").classList.add("hidden");
    $("#search-results").replaceChildren();
    $("#search-summary").textContent = "";
  }

  async function searchYouTube() {
    const artist = $("#search-artist").value.trim();
    const title = $("#search-title").value.trim();
    if (!artist && !title) return message(t("searchNeedQuery"), "error");
    const button = $("#search-button");
    button.disabled = true;
    button.textContent = t("searching");
    try {
      const { search } = await request("/api/search", {
        method: "POST",
        body: JSON.stringify({
          artist,
          title,
          youtube_browser: $("#youtube-browser").value,
        }),
      });
      state.searchResults = search.results || [];
      state.selectedSearch = state.searchResults[0] || null;
      renderSearchResults();
    } catch (error) {
      invalidateSearch();
      message(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = t("searchButton");
    }
  }

  function renderSearchResults() {
    const panel = $("#search-results-panel");
    const list = $("#search-results");
    list.replaceChildren();
    $("#search-summary").textContent = t("searchSummary").replace("{total}", state.searchResults.length);
    state.searchResults.forEach((hit) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "search-hit" + (state.selectedSearch === hit ? " is-selected" : "");
      const heading = document.createElement("strong");
      heading.textContent = hit.title || "YouTube item";
      const channel = document.createElement("small");
      channel.textContent = hit.channel || "";
      const duration = document.createElement("small");
      duration.textContent = hit.duration_label || "";
      row.append(heading, channel, duration);
      row.addEventListener("click", () => {
        state.selectedSearch = hit;
        renderSearchResults();
      });
      list.appendChild(row);
    });
    panel.classList.toggle("hidden", !state.searchResults.length || state.source !== "search");
  }

  function renderDownloadLog(lines) {
    const log = $("#download-log");
    log.replaceChildren();
    if (!lines.length) {
      log.textContent = "…";
      return;
    }
    lines.forEach((line, index) => {
      DownloadFlow.logFragments(line).forEach((part) => {
        if (!part.className) {
          log.append(part.text);
          return;
        }
        const span = document.createElement("span");
        span.className = part.className;
        span.textContent = part.text;
        log.append(span);
      });
      if (index < lines.length - 1) log.append("\n");
    });
  }

  function renderJob(job) {
    $("#status-panel").classList.add("is-visible");
    const completed = Number(job.completed || 0);
    const failed = Number(job.failed || 0);
    const existing = Number(job.existing || 0);
    const total = Number(job.total || 0);
    const isPaused = job.state === "paused";
    const isStopped = job.state === "stopped";
    const finished = job.state === "complete" || job.state === "failed" || isStopped;
    const isFailed = job.state === "failed";
    const badge = $("#status-badge");
    const badgeKey = isFailed ? "attention" : isStopped ? "stopped" : isPaused ? "paused" : finished ? "finished" : "working";
    badge.textContent = t(badgeKey);
    badge.className = `badge${isFailed ? " is-failed" : isStopped ? " is-stopped" : isPaused ? " is-paused" : finished ? "" : " is-running"}`;
    const titleKey = isFailed ? "needsAttention" : isStopped ? "stoppedTitle" : isPaused ? "pausedTitle" : finished ? "ready" : "building";
    $("#status-title").textContent = t(titleKey);
    $("#status-copy").textContent = job.message || t("working");
    $("#current-track").textContent = job.current || (finished ? job.output_dir : "");
    renderDownloadLog(job.log || []);
    $("#pause-download").classList.toggle("hidden", finished || isPaused);
    $("#resume-download").classList.toggle("hidden", !isPaused);
    $("#stop-download").classList.toggle("hidden", finished);
    const progress = $("#progress");
    if (total && (finished || completed || failed || existing || isPaused)) {
      progress.style.width = `${Math.min(100, Math.round(((completed + failed + existing) / total) * 100))}%`;
      progress.style.marginLeft = "0";
      progress.classList.remove("is-indeterminate");
    } else {
      progress.style.width = "";
      progress.style.marginLeft = "";
      progress.classList.add("is-indeterminate");
    }
    if (finished) {
      setWorking(false);
      state.lastJobFinished = true;
      window.clearInterval(state.polling);
      state.polling = null;
      loadHistory();
      const nextUrl = state.pendingUrl;
      if (nextUrl) {
        state.pendingUrl = "";
        $("#source-url").value = nextUrl;
        applyPastedUrl(nextUrl);
        startDownload();
      }
    }
  }

  async function pollJob() {
    if (!state.jobId) return;
    const requestedId = state.jobId;
    try {
      const { job } = await request(`/api/job?id=${encodeURIComponent(requestedId)}`);
      if (state.jobId !== requestedId || flow.shouldIgnoreJobSnapshot(job, state.jobId)) return;
      renderJob(job);
    } catch (error) {
      if (state.jobId !== requestedId) return;
      window.clearInterval(state.polling);
      state.polling = null;
      setWorking(false);
      message(error.message, "error");
    }
  }

  async function controlJob(action) {
    if (!state.jobId) return;
    try {
      const { job } = await request(`/api/job/${action}`, {
        method: "POST",
        body: JSON.stringify({ id: state.jobId }),
      });
      renderJob(job);
    } catch (error) {
      message(error.message, "error");
    }
  }

  function requestStopDownload() {
    if (!state.jobId) return;
    if (window.confirm(state.language === "it"
      ? "Interrompere il download? I brani già salvati restano nella cartella."
      : "Stop this download? Tracks already saved will stay in your folder.")) {
      controlJob("stop");
    }
  }

  async function startDownload(event) {
    if (event) event.preventDefault();
    if (state.working) return message(t("alreadyDownloading"));
    const outputDir = $("#output-directory").value.trim();
    if (!outputDir) return message(t("chooseFolderFirst"), "error");
    if (!$("#rights-confirmed").checked) return message(t("permission"), "error");
    if (state.source === "search" && !state.selectedSearch) return message(t("searchFirst"), "error");
    const url = $("#source-url").value.trim();
    const playlistLink = flow.isDirectPlaylistLink(
      state.source, url, $("#download-type").value
    );
    const singleFolder = playlistLink && $("#single-folder").checked;
    const payload = {
      source: state.source, output_dir: outputDir, inbox_folder: $("#inbox-folder").value.trim() || "_inbox", rights_confirmed: true,
      url, tracks: $("#song-list").value,
      download_type: $("#download-type").value, youtube_browser: $("#youtube-browser").value,
      prepared_tracks: flow.preparedTracksForPayload(state, url),
      audio_format: $("#audio-format").value,
      rekordbox_playlist: $("#rekordbox-playlist").checked,
      year_folders: $("#year-folders").checked,
      year_month_folders: $("#year-month-folders").checked,
      single_folder: singleFolder,
      playlist_folder: singleFolder ? $("#playlist-folder").value.trim() : "",
      extract_suggested_stems: $("#extract-suggested-stems").checked,
      playlist_name: $("#playlist-name").value.trim(),
    };
    setWorking(true);
    const resumePaste = state.lastJobFinished;
    state.lastJobFinished = false;
    $("#status-panel").classList.add("is-visible");
    try {
      const { job } = await request("/api/download", { method: "POST", body: JSON.stringify(payload) });
      state.jobId = job.id;
      renderJob(job);
      state.polling = window.setInterval(pollJob, 900);
      pollJob();
    } catch (error) {
      setWorking(false);
      state.lastJobFinished = resumePaste;
      message(error.message, "error");
    }
  }

  async function savePreferences(showMessage = false) {
    preferenceSave = preferenceSave.catch(() => {}).then(async () => {
      const current = await request("/api/config");
      const { settings } = await request("/api/config", {
        method: "POST",
        body: JSON.stringify({
          ...current.settings,
          github_repository: $("#update-repository").value.trim() || current.settings.github_repository,
          download_dir: $("#output-directory").value.trim(),
          inbox_folder: $("#inbox-folder").value.trim() || "_inbox",
          history_info: JSON.stringify(state.historyInfo),
          language: state.language,
          audio_format: $("#audio-format").value,
          youtube_browser: $("#youtube-browser").value,
          year_folders: String($("#year-folders").checked),
          year_month_folders: String($("#year-month-folders").checked),
          rekordbox_playlist: String($("#rekordbox-playlist").checked),
          extract_suggested_stems: String($("#extract-suggested-stems").checked),
          rekordbox_sync_enabled: String($("#rekordbox-sync-enabled").checked),
          rbsync_command: $("#rbsync-command").value.trim(),
          rbsync_allow_untested: String($("#rbsync-allow-untested").checked),
        }),
      });
      globalThis.MusicSettings?.refreshSummary();
      if (showMessage) message(t("folderSaved"), "success");
      return settings;
    });
    return preferenceSave;
  }

  async function pickFolder() {
    try {
      const { path } = await request("/api/pick-folder", {
        method: "POST",
        body: JSON.stringify({ current: $("#output-directory").value }),
      });
      if (path) {
        $("#output-directory").value = path;
        invalidatePreview();
        await savePreferences(false);
        await scanLibrary();
      }
      else message(t("folderCancelled"));
    } catch (error) {
      message(error.message, "error");
    }
  }

  async function loadHistory() {
    try {
      const { entries } = await request("/api/history");
      state.history = entries;
      renderHistory();
    } catch (error) {
      $("#history-list").textContent = error.message;
    }
  }

  const historyInfoFields = ["releaseDate", "downloadDate", "albumInfo", "durationInfo", "sourceInfo", "pathInfo"];

  function restoreHistoryInfo(value) {
    try {
      const saved = JSON.parse(value || "[]");
      state.historyInfo = Array.isArray(saved) ? historyInfoFields.filter((key) => saved.includes(key)) : [];
    } catch (_error) { state.historyInfo = []; }
  }

  function renderHistoryInfoOptions() {
    const options = $("#history-info-options");
    if (!options) return;
    options.replaceChildren();
    historyInfoFields.forEach((key) => {
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = state.historyInfo.includes(key);
      checkbox.addEventListener("change", () => {
        state.historyInfo = checkbox.checked ? [...new Set([...state.historyInfo, key])] : state.historyInfo.filter((field) => field !== key);
        savePreferences(false).catch((error) => message(error.message, "error"));
        renderHistory();
      });
      const text = document.createElement("span"); text.textContent = t(key);
      label.append(checkbox, text); options.appendChild(label);
    });
  }

  function songInfoValue(entry, key) {
    const tags = entry.tags || {};
    if (key === "releaseDate") return tags.year || entry.released_at || "";
    if (key === "downloadDate") {
      if (entry.source === "existing" && !entry.download_confirmed) return "";
      const date = new Date(entry.downloaded_at || "");
      return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(state.language);
    }
    if (key === "albumInfo") return tags.album || "";
    if (key === "durationInfo") {
      const seconds = Math.floor(Number(entry.duration_ms || 0) / 1000);
      return seconds > 0 ? `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}` : "";
    }
    if (key === "sourceInfo") return entry.source === "existing" ? t("existing") : entry.source || "";
    if (key === "pathInfo") return entry.path || "";
    return "";
  }

  function renderPlayerSongOptions() {
    const select = $("#player-song-select");
    if (!select) return;
    const available = state.history.filter((entry) => entry.available);
    const current = state.queue[state.queueIndex];
    select.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = t("chooseDownloadedSong");
    select.append(placeholder);
    available.forEach((entry) => {
      const option = document.createElement("option");
      option.value = entry.id;
      option.textContent = entry.label || [entry.artist, entry.title].filter(Boolean).join(" — ") || entry.path;
      select.append(option);
    });
    select.disabled = !available.length;
    select.value = current && available.some((entry) => entry.id === current.id) ? current.id : "";
  }

  function renderHistory() {
    const list = $("#history-list");
    if (!list) return;
    list.replaceChildren();
    renderHistoryInfoOptions();
    renderPlayerSongOptions();
    const filtered = filteredHistory();
    const pages = Math.max(1, Math.ceil(filtered.length / 25));
    state.historyPage = Math.min(state.historyPage, pages - 1);
    const start = state.historyPage * 25;
    const visible = filtered.slice(start, start + 25);
    $("#history-count").textContent = state.language === "it"
      ? `${filtered.length} brani · Pagina ${state.historyPage + 1} di ${pages}`
      : `${filtered.length} songs · Page ${state.historyPage + 1} of ${pages}`;
    $("#history-prev").disabled = state.historyPage === 0;
    $("#history-next").disabled = state.historyPage >= pages - 1;
    $("#history-archive-page").disabled = !visible.some((entry) => !entry.archived);
    if (!filtered.length) {
      const empty = document.createElement("p");
      empty.className = "helper";
      empty.textContent = t("historyEmpty");
      list.appendChild(empty);
      return;
    }
    visible.forEach((entry) => {
      const row = document.createElement("div");
      row.className = `history-item${entry.available ? "" : " is-missing"}`;
      const play = document.createElement("button");
      play.type = "button";
      play.className = "play-button";
      play.textContent = "▶";
      play.title = `${t("play")} ${entry.label}`;
      play.setAttribute("aria-label", play.title);
      play.disabled = !entry.available;
      play.addEventListener("click", () => playEntry(entry.id));
      const copy = document.createElement("div");
      copy.className = "song-copy";
      const title = document.createElement("div");
      title.className = "history-title";
      title.textContent = entry.title || entry.label;
      const artist = document.createElement("div");
      artist.className = "history-meta";
      artist.textContent = `${entry.artist || "—"} · ${String(entry.format).toUpperCase()}`;
      copy.append(title, artist);
      const tags = entry.tags || {};
      const cells = ["genre", "bpm", "key"].map((key) => {
        const cell = document.createElement("div");
        cell.className = "song-tag";
        cell.dataset.label = key === "key" ? "Key / Camelot" : key.toUpperCase();
        const value = document.createElement("span");
        value.textContent = key === "key" && tags.key ? `${tags.key} / ${entry.camelot || "—"}` : tags[key] || t("missingTag");
        const source = document.createElement("small");
        source.textContent = key === "genre" && tags.genre && (entry.missing_fields || []).includes("genre") ? t("genericGenre") : tags[key] ? sourceLabel((entry.tag_sources || {})[key] || "file") : "";
        cell.append(value, source);
        return cell;
      });
      const status = document.createElement("span");
      status.title = !entry.available ? entry.path : entry.tag_error || (entry.missing_fields || []).join(", ");
      status.className = `tag-status ${entry.needs_review !== false ? "needs-review" : "complete"}`;
      status.textContent = !entry.available ? t("missing") : entry.needs_review !== false ? t("needsReview") : t("readyTags");
      const actions = document.createElement("details");
      actions.className = "song-actions";
      const summary = document.createElement("summary");
      summary.textContent = t("actions");
      actions.addEventListener("toggle", () => {
        if (actions.open) document.querySelectorAll(".song-actions[open]").forEach((other) => {
          if (other !== actions) other.open = false;
        });
      });
      const menu = document.createElement("div");
      menu.className = "song-menu";
      const button = (label, callback, disabled = false) => {
        const node = document.createElement("button");
        node.type = "button"; node.textContent = label; node.disabled = disabled;
        node.addEventListener("click", () => { actions.open = false; callback(); });
        menu.appendChild(node);
      };
      button(t("locateFile"), () => locateEntry(entry));
      button(t("editTags"), () => openTagEditor(entry), !entry.available);
      button(t("findMetadata"), () => startLibraryTask(true, [entry.id]), !entry.available);
      button(t("exportPlaylist"), async () => {
        try {
          const { paths } = await request("/api/playlist/export", { method: "POST", body: JSON.stringify({
            id: entry.id, name: $("#playlist-name").value.trim() || "DJ Playlist",
          }) });
          message(`Rekordbox: ${paths.rekordbox} · Serato: ${paths.serato}`);
        } catch (error) { message(error.message, "error"); }
      }, !entry.available);
      button(t(entry.archived ? "restoreSong" : "archiveSong"), () => setArchived([entry.id], !entry.archived));
      actions.append(summary, menu);
      row.append(play, copy, ...cells, status, actions);
      if (state.historyInfo.length) {
        const info = document.createElement("dl");
        info.className = "song-extra-info";
        historyInfoFields.filter((key) => state.historyInfo.includes(key)).forEach((key) => {
          const field = document.createElement("div");
          const label = document.createElement("dt"); label.textContent = t(key);
          const value = document.createElement("dd"); value.textContent = songInfoValue(entry, key) || t("unknownInfo");
          field.append(label, value); info.appendChild(field);
        });
        row.appendChild(info);
      }
      list.appendChild(row);
    });
  }

  function locateEntry(entry) {
    state.locateId = entry.id;
    $("#locate-path").value = entry.path;
    $("#locate-status").textContent = "";
    $("#locate-dialog").showModal();
  }

  async function relinkFile() {
    $("#save-locate").disabled = true;
    try {
      const { entries } = await request("/api/history/relink", { method: "POST", body: JSON.stringify({id: state.locateId, path: $("#locate-path").value.trim()}) });
      state.history = entries; renderHistory(); $("#locate-dialog").close();
    } catch (error) { $("#locate-status").textContent = error.message; }
    finally { $("#save-locate").disabled = false; }
  }

  function filteredHistory() {
    const query = $("#history-search").value.trim().toLocaleLowerCase();
    const view = $("#history-view").value || "active";
    return state.history.filter((entry) => {
      if (view === "active" && entry.archived) return false;
      if (view === "archived" && !entry.archived) return false;
      if (view === "missing" && entry.available) return false;
      if (view === "review" && (entry.archived || entry.needs_review === false)) return false;
      if (view === "ready" && (entry.archived || entry.needs_review !== false)) return false;
      if (view === "inbox" && (entry.archived || !entry.path.includes(`/${$("#inbox-folder").value.trim() || "_inbox"}/`))) return false;
      return !query || [entry.label, entry.artist, entry.title, entry.path, entry.format, entry.source, ...Object.values(entry.tags || {})]
        .filter(Boolean).join(" ").toLocaleLowerCase().includes(query);
    });
  }

  async function setArchived(ids, archived) {
    try {
      const { entries } = await request("/api/history/archive", {
        method: "POST", body: JSON.stringify({ ids, archived }),
      });
      state.history = entries;
      renderHistory();
    } catch (error) { message(error.message, "error"); }
  }

  function sourceLabel(source) {
    return ({ file: t("sourceFile"), manual: t("sourceManual"), "audio-analysis": t("sourceAudio"),
      "catalog:beatport": "Beatport", "catalog:musicbrainz": "MusicBrainz", "library-index": t("sourceIndex"), "catalog:apple": "Apple · " + t("catalogGenre"), "catalog:lastfm": "Last.fm", "filename-hint": t("filenameHint"), "unhelpful": t("genericGenre"), missing: t("missingTag") })[source] || source;
  }

  function openTagEditor(entry) {
    $("#tag-panel-title").textContent = entry.label;
    $("#tag-panel-body").replaceChildren(tagEditor(entry));
    $("#tag-panel").showModal();
    $("#tag-panel-body").querySelector("details").open = true;
  }

  function tagEditor(entry) {
    const section = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = t("editTags");
    section.appendChild(summary);
    let loaded = false;
    section.addEventListener("toggle", async () => {
      if (!section.open || loaded) return;
      loaded = true;
      const form = document.createElement("form");
      form.className = "tag-editor";
      section.appendChild(form);
      try {
        const { tags } = await request("/api/tags/read", { method: "POST", body: JSON.stringify({ id: entry.id }) });
        const inputs = {};
        const labels = state.language === "it"
          ? { title: "Titolo", artist: "Artista", album: "Album", genre: "Genere", bpm: "BPM", key: "Tonalità / Camelot", year: "Anno", grouping: "Raggruppamento", comment: "Commenti" }
          : { title: "Title", artist: "Artist", album: "Album", genre: "Genre", bpm: "BPM", key: "Key / Camelot", year: "Year", grouping: "Grouping", comment: "Comments" };
        Object.entries(labels).forEach(([key, label]) => {
          const field = document.createElement("label");
          field.textContent = label;
          const input = document.createElement("input");
          input.type = "text";
          input.value = tags[key] || "";
          input.name = key;
          inputs[key] = input;
          field.appendChild(input);
          form.appendChild(field);
        });
        const camelot = document.createElement("p");
        camelot.className = "helper";
        camelot.textContent = `Camelot: ${tags.camelot || "—"}`;
        const save = document.createElement("button");
        save.type = "submit";
        save.className = "secondary";
        save.textContent = state.language === "it" ? "Salva tag nel file" : "Save tags to file";
        const status = document.createElement("p");
        status.setAttribute("role", "status");
        form.append(camelot, save, status);
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          save.disabled = true;
          try {
            const values = Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.value]));
            const result = await request("/api/tags/save", { method: "POST", body: JSON.stringify({ id: entry.id, tags: values }) });
            inputs.key.value = result.tags.key;
            camelot.textContent = `Camelot: ${result.tags.camelot || "—"}`;
            status.textContent = state.language === "it" ? "Tag salvati." : "Tags saved. Reload tags in your DJ app to see changes.";
            entry.title = result.tags.title;
            entry.artist = result.tags.artist;
            entry.label = [entry.artist, entry.title].filter(Boolean).join(" - ");
            await loadHistory();
          } catch (error) { status.textContent = error.message; }
          finally { save.disabled = false; }
        });
      } catch (error) {
        form.textContent = error.message;
        loaded = false;
        form.remove();
        message(error.message, "error");
      }
    });
    return section;
  }

  function playEntry(entryId) {
    const selected = state.history.find((entry) => entry.id === entryId);
    state.queue = state.history
      .filter((entry) => entry.available && selected && entry.playlist_id === selected.playlist_id)
      .reverse();
    state.queueIndex = state.queue.findIndex((entry) => entry.id === entryId);
    playCurrent();
  }

  function playDownloadedEntry(entryId) {
    const available = state.history.filter((entry) => entry.available);
    const index = available.findIndex((entry) => entry.id === entryId);
    if (index < 0) return;
    state.queue = available.map((entry) => ({
      id: entry.id,
      label: entry.label,
      playlist_id: entry.playlist_id || "",
    }));
    state.queueIndex = index;
    playCurrent();
  }

  function formatPlayerTime(time) {
    return Number.isFinite(time)
      ? `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, "0")}`
      : "0:00";
  }

  function drawPlayerWaveform() {
    const canvas = $("#player-waveform");
    if (!canvas || typeof canvas.getContext !== "function") return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(1, Math.round(canvas.clientWidth || 520));
    const height = Math.max(1, Math.round(canvas.clientHeight || 62));
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const context = canvas.getContext("2d");
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    const audio = $("#audio-player");
    const hasTrack = Boolean(state.waveformTrackId);
    const peaks = state.waveformPeaks;
    const count = peaks.length || 96;
    const step = width / count;
    const barWidth = Math.max(1, step - 1.5);
    const progress = hasTrack && Number.isFinite(audio.duration) && audio.duration > 0
      ? Math.max(0, Math.min(1, audio.currentTime / audio.duration))
      : 0;
    for (let index = 0; index < count; index++) {
      const x = index * step + (step - barWidth) / 2;
      const peak = peaks.length ? Number(peaks[index]) || 0 : 0;
      const barHeight = peaks.length ? Math.max(2, peak * (height - 12)) : 2;
      const played = hasTrack && (x + barWidth / 2) / width <= progress;
      context.fillStyle = played ? "#6348e6" : peaks.length ? "#c9c1dc" : "#e3deeb";
      context.fillRect(x, (height - barHeight) / 2, barWidth, barHeight);
    }
    if (hasTrack && Number.isFinite(audio.duration) && audio.duration > 0) {
      const playhead = Math.max(1, Math.min(width - 1, progress * width));
      context.fillStyle = "#4730be";
      context.fillRect(playhead - 1, 4, 2, height - 8);
    }
  }

  function updatePlayerProgress() {
    const audio = $("#audio-player");
    const position = Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
    const duration = Number.isFinite(audio.duration) ? audio.duration : 0;
    $("#player-seek").value = duration ? position / duration * 100 : 0;
    $("#player-time").textContent = formatPlayerTime(position);
    $("#player-duration").textContent = formatPlayerTime(duration);
    drawPlayerWaveform();
    updatePlayerControls();
  }

  function updatePlayerControls() {
    const hasTrack = state.queueIndex >= 0 && state.queueIndex < state.queue.length;
    const audio = $("#audio-player");
    $("#player-toggle").disabled = !hasTrack;
    $("#player-stop").disabled = !hasTrack;
    $("#player-previous").disabled = !hasTrack || (state.queueIndex === 0 && audio.currentTime <= 3);
    $("#player-next").disabled = !hasTrack || state.queueIndex >= state.queue.length - 1;
  }

  function stopPlayerPlayback() {
    const audio = $("#audio-player");
    audio.pause();
    try {
      audio.currentTime = 0;
    } catch (_error) {
      // Metadata may not be ready yet; the track is already paused.
    }
    setPlayerPlaybackState(false);
    updatePlayerProgress();
  }

  function setPlayerPlaybackState(playing) {
    const toggle = $("#player-toggle");
    toggle.innerHTML = playing
      ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h4v14H7zM14 5h4v14h-4z" /></svg>'
      : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5l11 7-11 7z" /></svg>';
    const label = t(playing ? "pause" : "play");
    toggle.title = label;
    toggle.setAttribute("aria-label", label);
    $("#player-status-dot").classList.toggle("is-playing", playing);
  }

  async function loadPlayerWaveform(trackId, requestId) {
    try {
      const { waveform } = await request(`/api/waveform?id=${encodeURIComponent(trackId)}`);
      if (requestId !== state.waveformRequest || trackId !== state.waveformTrackId) return;
      state.waveformPeaks = Array.isArray(waveform?.peaks) ? waveform.peaks : [];
    } catch (_error) {
      if (requestId === state.waveformRequest) state.waveformPeaks = [];
    }
    if (requestId === state.waveformRequest) drawPlayerWaveform();
  }

  function playCurrent() {
    if (state.queueIndex < 0 || state.queueIndex >= state.queue.length) return;
    const entry = state.queue[state.queueIndex];
    const player = $("#audio-player");
    state.waveformTrackId = entry.id;
    state.waveformPeaks = [];
    const waveformRequest = ++state.waveformRequest;
    player.src = `/api/media?id=${encodeURIComponent(entry.id)}`;
    $("#player-title").textContent = entry.label;
    $("#player-title").title = entry.label;
    const select = $("#player-song-select");
    if (select) select.value = entry.id;
    updatePlayerProgress();
    setPlayerPlaybackState(true);
    loadPlayerWaveform(entry.id, waveformRequest);
    player.play().catch((error) => {
      setPlayerPlaybackState(false);
      message(error.message, "error");
    });
  }

  function skipPlayerTrack(direction) {
    const audio = $("#audio-player");
    if (direction < 0 && audio.currentTime > 3) {
      audio.currentTime = 0;
      updatePlayerProgress();
      return;
    }
    const nextIndex = state.queueIndex + direction;
    if (nextIndex < 0 || nextIndex >= state.queue.length) return;
    state.queueIndex = nextIndex;
    playCurrent();
  }

  async function scanLibrary() { return startLibraryTask(false); }

  async function startLibraryTask(repair = false, ids = null) {
    const directory = $("#output-directory").value;
    if (!directory) return message(t("chooseFolderFirst"), "error");
    try {
      const { task } = await request("/api/library/start", {
        method: "POST", body: JSON.stringify({ directory, repair, ids, lastfm_api_key: $("#lastfm-api-key").value.trim() }),
      });
      state.libraryTask = task;
      $("#library-task").classList.remove("hidden");
      $("#metadata-proposals").replaceChildren();
      updateMetadataSelection();
      $("#apply-metadata").classList.add("hidden");
      renderLibraryTask(task);
      window.clearInterval(state.libraryPolling);
      state.libraryPolling = window.setInterval(pollLibraryTask, 1000);
      pollLibraryTask();
    } catch (error) { message(error.message, "error"); }
  }

  function renderLibraryTask(task) {
    state.libraryTask = task;
    const running = task.state === "running";
    $("#scan-library").disabled = running;
    $("#repair-library").disabled = running;
    $("#cancel-library-task").classList.toggle("hidden", !running);
    $("#library-task-status").textContent = `${task.kind === "repair" ? t("findMetadata") : t("rescanLibrary")} · ${task.state === "ready" ? t("taskFinished") : task.state} · ${task.completed}/${task.total}${task.current ? ` · ${task.current}` : ""}`;
    if (!running) {
      const summary = task.summary || {};
      $("#library-summary").textContent = `${summary.total || 0} ${t("songsLabel")} · ${summary.needs_review || 0} ${t("needsReview")} · ${summary.relinked || 0} ${t("relinkedCount")}`;
      const proposals = $("#metadata-proposals");
      proposals.replaceChildren();
      (task.proposals || []).forEach((proposal) => {
        const group = document.createElement("fieldset");
        const legend = document.createElement("legend");
        legend.textContent = proposal.label;
        group.appendChild(legend);
        Object.entries(proposal.fields).forEach(([key, suggestion]) => {
          const label = document.createElement("label");
          const check = document.createElement("input");
          check.type = "checkbox";
          check.dataset.id = proposal.id;
          check.dataset.field = key;
          // Estimates and catalog matches require an explicit choice.
          const text = document.createElement("span");
          text.textContent = `${key}: ${suggestion.previous ? `${suggestion.previous} → ` : ""}${suggestion.value} · ${sourceLabel(suggestion.source)}`;
          label.append(check, text);
          if (suggestion.url) {
            const link = document.createElement("a");
            link.href = suggestion.url; link.target = "_blank"; link.rel = "noreferrer"; link.textContent = t("sourceLink");
            label.appendChild(link);
          }
          group.appendChild(label);
        });
        proposals.appendChild(group);
      });
      (task.warnings || []).forEach((warning) => {
        const notice = document.createElement("p"); notice.className = "helper";
        notice.textContent = warning; proposals.appendChild(notice);
      });
      if ((task.errors || []).length) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = `${t("lookupErrors")} (${task.errors.length})`;
        details.appendChild(summary);
        task.errors.forEach((error) => {
          const line = document.createElement("p"); line.className = "helper";
          line.textContent = error; details.appendChild(line);
        });
        proposals.appendChild(details);
      }
      if ((task.unresolved || []).length) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = `${t("unresolvedMetadata")} (${task.unresolved.length})`;
        details.appendChild(summary);
        task.unresolved.forEach((song) => {
          const line = document.createElement("p"); line.className = "helper";
          line.textContent = `${song.label}: ${song.fields.map((field) => `${field} — ${t((song.reasons || {})[field] || "no-catalog-match")}`).join("; ")}`;
          details.appendChild(line);
        });
        proposals.appendChild(details);
      }
      if (task.kind === "repair" && task.state === "ready" && !(task.proposals || []).length) {
        const empty = document.createElement("p"); empty.textContent = t((task.unresolved || []).length ? "noProposals" : "noRemainingMetadata"); proposals.appendChild(empty);
      }
      $("#apply-metadata").classList.toggle("hidden", !(task.proposals || []).length);
      updateMetadataSelection();
    }
  }

  async function pollLibraryTask() {
    try {
      const { task } = await request("/api/library/task");
      if (!task) return;
      renderLibraryTask(task);
      if (task.state !== "running") {
        window.clearInterval(state.libraryPolling); state.libraryPolling = null;
        await loadHistory();
      }
    } catch (error) {
      window.clearInterval(state.libraryPolling); state.libraryPolling = null;
      $("#scan-library").disabled = false; $("#repair-library").disabled = false;
      message(error.message, "error");
    }
  }

  function updateMetadataSelection() {
    const fields = [...document.querySelectorAll('#metadata-proposals input[type="checkbox"]')];
    const selected = fields.filter((field) => field.checked).length;
    const all = $("#metadata-select-all");
    all.checked = fields.length > 0 && selected === fields.length;
    all.indeterminate = selected > 0 && selected < fields.length;
    $("#metadata-select-all-control").classList.toggle("hidden", fields.length === 0);
  }

  function selectAllMetadata() {
    const checked = $("#metadata-select-all").checked;
    document.querySelectorAll('#metadata-proposals input[type="checkbox"]').forEach((field) => {
      field.checked = checked;
    });
    updateMetadataSelection();
  }

  async function applyMetadata() {
    const selected = new Map();
    document.querySelectorAll("#metadata-proposals input:checked").forEach((node) => {
      if (!selected.has(node.dataset.id)) selected.set(node.dataset.id, []);
      selected.get(node.dataset.id).push(node.dataset.field);
    });
    if (!selected.size) return message(t("chooseProposals"));
    $("#apply-metadata").disabled = true;
    try {
      const { saved, task } = await request("/api/library/apply", { method: "POST", body: JSON.stringify({
        id: state.libraryTask.id, selections: [...selected].map(([id, fields]) => ({ id, fields })),
      }) });
      message(`${saved} ${t("tagsSavedCount")}`);
      renderLibraryTask(task);
      await loadHistory();
    } catch (error) { message(error.message, "error"); }
    finally { $("#apply-metadata").disabled = false; }
  }

  async function showUpdates() {
    $("#update-dialog").classList.add("is-visible");
    $("#update-title").textContent = "Checking for updates…";
    $("#install-update").classList.add("hidden");
    $("#release-link").classList.add("hidden");
    try {
      const status = await request("/api/update-status");
      $("#update-title").textContent = status.available ? "An update is available" : "Updates";
      $("#update-message").textContent = status.message;
      $("#install-update").classList.toggle("hidden", !status.can_install);
      if (status.release_url) {
        $("#release-link").href = status.release_url;
        $("#release-link").classList.remove("hidden");
      }
    } catch (error) {
      $("#update-message").textContent = error.message;
    }
  }

  async function installUpdate() {
    $("#install-update").disabled = true;
    try {
      const result = await request("/api/install-update", { method: "POST", body: "{}" });
      $("#update-message").textContent = result.message;
      $("#install-update").classList.add("hidden");
    } finally {
      $("#install-update").disabled = false;
    }
  }

  async function quit() {
    if (state.working && !window.confirm("A download is still running. Quit anyway?")) return;
    await request("/api/quit", { method: "POST", body: "{}" });
    document.body.innerHTML = `<main class="page"><section class="panel main-panel"><h1>${state.language === "it" ? "Alla prossima." : "See you next time."}</h1></section></main>`;
  }

  const watchlistStatusKeys = {
    up_to_date: "playlistStatusUpToDate",
    updated: "playlistStatusUpdated",
    partial: "playlistStatusPartial",
    failed: "playlistStatusFailed",
    downloading: "playlistStatusDownloading",
    checking: "playlistStatusChecking",
    cancelled: "playlistStatusCancelled",
  };

  function watchlistStatusLabel(status) {
    return t(watchlistStatusKeys[status] || "playlistNotChecked");
  }

  function nextWatchlistKey() {
    state.watchlistKey += 1;
    return `watchlist-${state.watchlistKey}`;
  }

  function watchlistEntryFromServer(item) {
    return {
      _key: nextWatchlistKey(),
      id: String(item.id || ""),
      name: String(item.name || ""),
      url: String(item.url || ""),
      folder: String(item.folder || ""),
      enabled: item.enabled !== false,
      year_folders: item.year_folders === true,
    };
  }

  function markWatchlistsDirty() {
    state.watchlistsDirty = true;
  }

  function setWatchlistsStatus(text) {
    const node = $("#watchlists-status");
    if (node) node.textContent = text;
  }

  function watchlistEntryState(entry) {
    if (!entry.id) return t("playlistPendingSave");
    const server = (state.watchlists?.playlists || []).find((item) => item.id === entry.id);
    if (!server) return t("playlistPendingSave");
    const info = server.state || {};
    if (!info.last_checked && !info.last_status) return t("playlistNotChecked");
    let text = watchlistStatusLabel(info.last_status);
    if (info.last_checked) {
      const moment = new Date(info.last_checked);
      text += ` · ${Number.isNaN(moment.getTime()) ? info.last_checked : moment.toLocaleString()}`;
    }
    if (info.last_error) text += ` · ${info.last_error}`;
    if (info.last_rekordbox_status) {
      text += ` · Rekordbox: ${info.last_rekordbox_message || info.last_rekordbox_status}`;
    }
    return text;
  }

  function watchlistSummaryInfo(entry) {
    const server = (state.watchlists?.playlists || []).find((item) => item.id === entry.id);
    const tracks = server?.tracks || [];
    const parts = [`${tracks.length} ${t("songsLabel")}`];
    if (entry.year_folders) parts.push("YYYY");
    const status = server?.state?.last_status;
    if (status) parts.push(watchlistStatusLabel(status));
    const added = tracks.filter((song) => song.is_new).length;
    if (added) parts.push(`+${added} ${t("newSongBadge")}`);
    return parts.join(" · ");
  }

  function updateWatchlistStatuses() {
    state.watchedPlaylists.forEach((entry) => {
      const summaryNode = document.querySelector(`[data-watchlist-summary-info="${entry._key}"]`);
      if (summaryNode) summaryNode.textContent = watchlistSummaryInfo(entry);
      const statusNode = document.querySelector(`[data-watchlist-status="${entry._key}"]`);
      if (statusNode) statusNode.textContent = watchlistEntryState(entry);
      const checkButton = document.querySelector(`[data-watchlist-check="${entry._key}"]`);
      if (checkButton) {
        const running = state.watchlists?.task?.state === "running" || state.watchlistBusy;
        checkButton.disabled = !entry.url.trim() || running;
      }
    });
    const running = state.watchlists?.task?.state === "running" || state.watchlistBusy;
    if ($("#check-watchlists")) $("#check-watchlists").disabled = Boolean(running);
    if ($("#stop-watchlists")) $("#stop-watchlists").disabled = !state.watchlists?.task;
  }

  function renderWatchlistTask() {
    const target = $("#watchlist-task");
    if (!target) return;
    const snapshot = state.watchlists;
    if (!snapshot) {
      target.textContent = "";
      updateWatchlistStatuses();
      return;
    }
    const parts = [];
    const task = snapshot.task;
    if (!task) parts.push(t("watchlistTaskIdle"));
    else if (task.state === "running") {
      parts.push(
        t("watchlistTaskRunning")
          .replace("{completed}", task.completed ?? 0)
          .replace("{total}", task.total ?? 0)
          .replace("{current}", task.current || "…")
      );
    } else if (task.state === "cancelled") parts.push(t("watchlistTaskCancelled"));
    else if (task.state === "failed") {
      parts.push(t("watchlistTaskFailed").replace("{error}", task.error || ""));
    } else parts.push(t("watchlistTaskReady"));
    (Array.isArray(task?.results) ? task.results : []).forEach((result) => {
      parts.push(
        t("watchlistTaskResult")
          .replace("{name}", result.name || "")
          .replace("{status}", watchlistStatusLabel(result.status))
          .replace("{added}", result.added ?? 0)
          .replace("{downloaded}", result.downloaded ?? 0)
          .replace("{existing}", result.existing ?? 0)
          .replace("{failed}", result.failed ?? 0)
      );
    });
    if (!snapshot.rights_confirmed) parts.push(t("watchlistRightsMissing"));
    else if ((snapshot.interval_minutes || 0) > 0) {
      parts.push(t("watchlistSchedulerOn").replace("{minutes}", snapshot.interval_minutes));
    } else parts.push(t("watchlistSchedulerOff"));
    target.textContent = parts.join(" · ");
    updateWatchlistStatuses();
  }

  function inspectorSongLabel(song) {
    return [song.artist, song.title].filter(Boolean).join(" — ")
      || song.label
      || (song.path ? song.path.split(/[\\/]/).pop() : "—");
  }

  function playInspectorSong(song, siblings) {
    if (!song.media_id) return;
    const playable = siblings.filter((item) => item.media_id);
    state.queue = playable.map((item) => ({
      id: item.media_id,
      label: inspectorSongLabel(item),
      playlist_id: "",
    }));
    state.queueIndex = playable.indexOf(song);
    playCurrent();
  }

  function inspectorSongRow(song, siblings) {
    const row = document.createElement("div");
    row.className = "history-item";
    const copy = document.createElement("div");
    copy.className = "song-copy";
    const title = document.createElement("div");
    title.className = "history-title";
    title.textContent = inspectorSongLabel(song);
    const meta = document.createElement("div");
    meta.className = "history-meta";
    const parts = [];
    if (song.year) parts.push(song.year);
    const tags = song.tags || {};
    if (tags.genre) parts.push(tags.genre);
    if (tags.bpm) parts.push(`${tags.bpm} BPM`);
    if (tags.key) parts.push(`${tags.key}${song.camelot ? ` / ${song.camelot}` : ""}`);
    if (song.available === false) parts.push(t("missing"));
    if (song.path) parts.push(song.path);
    meta.textContent = parts.join(" · ");
    meta.title = song.path || "";
    copy.append(title, meta);
    const tools = document.createElement("div");
    tools.className = "playlist-song-tools";
    if (song.badge) {
      const badge = document.createElement("span");
      badge.className = "existing-chip";
      badge.textContent = song.badge;
      tools.append(badge);
    }
    const play = document.createElement("button");
    play.type = "button";
    play.className = "play-button";
    play.textContent = "▶";
    play.title = `${t("play")} ${inspectorSongLabel(song)}`;
    play.setAttribute("aria-label", play.title);
    play.disabled = !song.media_id;
    play.addEventListener("click", () => playInspectorSong(song, siblings));
    const tagsButton = document.createElement("button");
    tagsButton.type = "button";
    tagsButton.className = "secondary";
    tagsButton.textContent = t("tagDetails");
    tagsButton.disabled = !song.media_id;
    tagsButton.addEventListener("click", () => openTagEditor({
      id: song.media_id,
      label: inspectorSongLabel(song),
      path: song.path || "",
      available: song.available !== false,
    }));
    tools.append(play, tagsButton);
    row.append(copy, tools);
    return row;
  }

  function capturePlaylistDisclosureStates() {
    document.querySelectorAll("[data-playlist-group]").forEach((group) => {
      state.playlistGroupOpen[group.dataset.playlistGroup] = group.open;
    });
    document.querySelectorAll("[data-watchlist-row]").forEach((row) => {
      state.watchlistRowsOpen[row.dataset.watchlistRow] = row.open;
    });
  }

  function watchlistRowStateKey(entry) {
    return entry.id || `draft:${entry._key}`;
  }

  function appendInspectorGroup(parent, label, songs, key) {
    const group = document.createElement("details");
    group.className = "playlist-song-group";
    group.dataset.playlistGroup = key;
    group.open = state.playlistGroupOpen[key] !== false;
    group.addEventListener("toggle", () => {
      state.playlistGroupOpen[key] = group.open;
    });
    const summary = document.createElement("summary");
    summary.textContent = `${label} (${songs.length})`;
    const list = document.createElement("div");
    list.className = "history-list";
    songs.forEach((song) => list.append(inspectorSongRow(song, songs)));
    group.append(summary, list);
    parent.append(group);
  }

  function inspectorFilteredSongs(songs) {
    const query = ($("#playlist-song-search")?.value || "").trim().toLocaleLowerCase();
    const filtered = songs.filter((song) => !query || [
      inspectorSongLabel(song), song.artist, song.title, song.path, song.year,
      ...Object.values(song.tags || {}),
    ].filter(Boolean).join(" ").toLocaleLowerCase().includes(query));
    const sort = $("#playlist-song-sort")?.value || "added-asc";
    const result = [...filtered];
    if (sort === "added-desc") result.reverse();
    if (sort === "az" || sort === "za") {
      result.sort((a, b) => inspectorSongLabel(a).localeCompare(inspectorSongLabel(b), undefined, { sensitivity: "base" }));
      if (sort === "za") result.reverse();
    }
    return result;
  }

  function renderPlaylistInspector() {
    const body = $("#playlist-inspector-body");
    if (!body) return;
    const inspector = $("#playlist-inspector");
    const summary = inspector ? inspector.querySelector("summary") : null;
    const playlists = state.watchlists?.playlists || [];
    let selected = playlists.find((item) => item.id === state.playlistInspectorId);
    if (!selected && playlists.length) {
      selected = playlists[0];
      state.playlistInspectorId = selected.id;
    }
    const job = state.watchlists?.download_job || {};
    const signature = JSON.stringify({
      language: state.language,
      id: selected?.id || "",
      name: selected?.name || selected?.folder || "",
      tracks: selected?.tracks || [],
      job: selected && job.playlist_id === selected.id ? job : {},
      query: $("#playlist-song-search")?.value || "",
      sort: $("#playlist-song-sort")?.value || "added-asc",
    });
    if (signature === state.playlistInspectorSignature) return;
    state.playlistInspectorSignature = signature;
    capturePlaylistDisclosureStates();
    body.replaceChildren();
    if (!selected) {
      if (summary) summary.textContent = t("playlistSongs");
      body.textContent = t("noPlaylistSelected");
      return;
    }
    if (summary) summary.textContent = `${t("playlistSongs")} · ${selected.name || selected.folder || selected.id}`;
    const tracks = selected.tracks || [];
    const downloadingSongs = [];
    if (job.playlist_id === selected.id) {
      if (job.current) downloadingSongs.push({ label: job.current, badge: t("playlistStatusDownloading") });
      (job.items || []).forEach((item) => {
        const badge = item.status === "failed"
          ? t("playlistStatusFailed")
          : item.status === "existing" ? t("existing") : t("playlistStatusDownloading");
        downloadingSongs.push({ ...item, badge });
      });
    }
    const newSongs = tracks.filter((song) => song.is_new).map((song) => ({ ...song, badge: t("newSongBadge") }));
    const existingSongs = tracks.filter((song) => !song.is_new);
    const visibleDownloading = inspectorFilteredSongs(downloadingSongs);
    const visibleNew = inspectorFilteredSongs(newSongs);
    const visibleExisting = inspectorFilteredSongs(existingSongs);
    if (visibleDownloading.length) appendInspectorGroup(body, t("songsDownloading"), visibleDownloading, `${selected.id}:downloading`);
    if (visibleNew.length) appendInspectorGroup(body, t("songsNew"), visibleNew, `${selected.id}:new`);
    if (visibleExisting.length) appendInspectorGroup(body, t("songsExisting"), visibleExisting, `${selected.id}:existing`);
    if (!visibleDownloading.length && !visibleNew.length && !visibleExisting.length) {
      const empty = document.createElement("p");
      empty.className = "helper";
      empty.textContent = tracks.length || downloadingSongs.length ? t("historyEmpty") : t("noPlaylistSongs");
      body.append(empty);
    }
  }

  function visibleWatchedPlaylists() {
    const query = ($("#watchlist-search")?.value || "").trim().toLocaleLowerCase();
    const sort = $("#watchlist-sort")?.value || "added-asc";
    const entries = state.watchedPlaylists.filter((entry) => !query || [
      entry.name, entry.url, entry.folder,
    ].filter(Boolean).join(" ").toLocaleLowerCase().includes(query));
    const result = [...entries];
    if (sort === "added-desc") result.reverse();
    if (sort === "az" || sort === "za") {
      result.sort((a, b) => (a.name || a.folder || a.url).localeCompare(
        b.name || b.folder || b.url, undefined, { sensitivity: "base" }
      ));
      if (sort === "za") result.reverse();
    }
    return result;
  }

  function setAllPlaylistSectionsOpen(open) {
    capturePlaylistDisclosureStates();
    state.watchedPlaylists.forEach((entry) => {
      state.watchlistRowsOpen[watchlistRowStateKey(entry)] = open;
    });
    Object.keys(state.playlistGroupOpen).forEach((key) => {
      state.playlistGroupOpen[key] = open;
    });
    const playlistIds = new Set((state.watchlists?.playlists || []).map((playlist) => playlist.id));
    if (state.playlistInspectorId) playlistIds.add(state.playlistInspectorId);
    playlistIds.forEach((playlistId) => {
      ["downloading", "new", "existing"].forEach((group) => {
        state.playlistGroupOpen[`${playlistId}:${group}`] = open;
      });
    });
    document.querySelectorAll("[data-watchlist-row]").forEach((row) => { row.open = open; });
    document.querySelectorAll("[data-playlist-group]").forEach((group) => { group.open = open; });
    renderWatchlists();
  }

  function renderWatchlists() {
    const rows = $("#watchlist-rows");
    if (!rows) return;
    capturePlaylistDisclosureStates();
    rows.replaceChildren();
    if (!state.watchedPlaylists.length) {
      const empty = document.createElement("p");
      empty.className = "watchlist-empty";
      empty.textContent = t("noWatchedPlaylists");
      rows.append(empty);
      renderWatchlistTask();
      renderPlaylistInspector();
      return;
    }
    const visible = visibleWatchedPlaylists();
    if (!visible.length) {
      const empty = document.createElement("p");
      empty.className = "watchlist-empty";
      empty.textContent = t("historyEmpty");
      rows.append(empty);
      renderWatchlistTask();
      renderPlaylistInspector();
      return;
    }
    const field = (labelText, value, placeholder, onInput) => {
      const wrapper = document.createElement("div");
      wrapper.className = "field";
      const label = document.createElement("label");
      label.textContent = labelText;
      const input = document.createElement("input");
      input.type = "text";
      input.autocomplete = "off";
      input.value = value;
      input.placeholder = placeholder;
      input.addEventListener("input", () => onInput(input.value));
      wrapper.append(label, input);
      return wrapper;
    };
    visible.forEach((entry) => {
      const card = document.createElement("details");
      card.className = "watchlist-row";
      const rowStateKey = watchlistRowStateKey(entry);
      card.dataset.watchlistRow = rowStateKey;
      card.open = state.watchlistRowsOpen[rowStateKey] !== false;
      card.addEventListener("toggle", () => {
        state.watchlistRowsOpen[rowStateKey] = card.open;
      });
      const summary = document.createElement("summary");
      summary.className = "watchlist-row-summary";
      const summaryName = document.createElement("span");
      summaryName.className = "watchlist-summary-name";
      summaryName.textContent = entry.name || entry.folder || entry.url || t("addPlaylist");
      const summaryInfo = document.createElement("span");
      summaryInfo.className = "watchlist-summary-info";
      summaryInfo.dataset.watchlistSummaryInfo = entry._key;
      summaryInfo.textContent = watchlistSummaryInfo(entry);
      summary.append(summaryName, summaryInfo);
      const grid = document.createElement("div");
      grid.className = "watchlist-row-grid";
      grid.append(
        field(t("watchlistNameColumn"), entry.name, "Chill Mix", (value) => {
          entry.name = value;
          summaryName.textContent = value || entry.folder || entry.url || t("addPlaylist");
          markWatchlistsDirty();
        }),
        field(t("watchlistUrlColumn"), entry.url, "https://…", (value) => {
          entry.url = value;
          markWatchlistsDirty();
        }),
        field(t("watchlistFolderColumn"), entry.folder, "Chill Mix", (value) => {
          entry.folder = value;
          markWatchlistsDirty();
        })
      );
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary danger icon-button";
      remove.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V5h6v2M7 7l1 13h8l1-13M10 11v6M14 11v6" /></svg>';
      remove.title = t("removePlaylist");
      remove.setAttribute("aria-label", remove.title);
      remove.addEventListener("click", () => {
        state.watchedPlaylists = state.watchedPlaylists.filter((candidate) => candidate !== entry);
        markWatchlistsDirty();
        renderWatchlists();
      });
      grid.append(remove);
      const meta = document.createElement("div");
      meta.className = "watchlist-row-meta";
      const enabledLabel = document.createElement("label");
      enabledLabel.className = "check";
      enabledLabel.style.marginTop = "0";
      const enabled = document.createElement("input");
      enabled.type = "checkbox";
      enabled.checked = entry.enabled !== false;
      enabled.addEventListener("change", () => {
        entry.enabled = enabled.checked;
        markWatchlistsDirty();
      });
      const enabledText = document.createElement("span");
      enabledText.textContent = t("enablePlaylist");
      enabledLabel.append(enabled, enabledText);
      const yearFoldersLabel = document.createElement("label");
      yearFoldersLabel.className = "check";
      yearFoldersLabel.style.marginTop = "0";
      const yearFolders = document.createElement("input");
      yearFolders.type = "checkbox";
      yearFolders.checked = entry.year_folders === true;
      yearFolders.addEventListener("change", () => {
        entry.year_folders = yearFolders.checked;
        markWatchlistsDirty();
      });
      const yearFoldersText = document.createElement("span");
      yearFoldersText.textContent = t("watchlistYearFolders");
      yearFoldersLabel.append(yearFolders, yearFoldersText);
      const stateText = document.createElement("span");
      stateText.className = "watchlist-state";
      stateText.dataset.watchlistStatus = entry._key;
      stateText.textContent = watchlistEntryState(entry);
      const actions = document.createElement("div");
      actions.className = "watchlist-row-actions";
      const songs = document.createElement("button");
      songs.type = "button";
      songs.className = "secondary";
      songs.textContent = t("viewSongs");
      songs.disabled = !entry.url.trim();
      songs.addEventListener("click", () => {
        selectPlaylistSongs(entry).catch((error) => setWatchlistsStatus(error.message));
      });
      const check = document.createElement("button");
      check.type = "button";
      check.className = "secondary";
      check.textContent = t("checkPlaylist");
      check.dataset.watchlistCheck = entry._key;
      check.disabled = !entry.url.trim();
      check.addEventListener("click", () => {
        checkPlaylistEntry(entry).catch((error) => setWatchlistsStatus(error.message));
      });
      const organize = document.createElement("button");
      organize.type = "button";
      organize.className = "secondary";
      organize.textContent = t("organizeByYear");
      organize.disabled = !entry.id;
      organize.addEventListener("click", () => {
        organizePlaylistByYear(entry).catch((error) => setWatchlistsStatus(error.message));
      });
      const sync = document.createElement("button");
      sync.type = "button";
      sync.className = "secondary";
      sync.textContent = t("syncRekordbox");
      sync.disabled = !entry.id;
      sync.addEventListener("click", () => {
        syncRekordboxPlaylist(entry).catch((error) => setWatchlistsStatus(error.message));
      });
      actions.append(songs, check, organize, sync);
      meta.append(enabledLabel, yearFoldersLabel, stateText, actions);
      card.append(summary, grid, meta);
      rows.append(card);
    });
    renderWatchlistTask();
    renderPlaylistInspector();
  }

  function applyWatchlistSnapshot(snapshot, { replaceRows = false } = {}) {
    state.watchlists = snapshot;
    if (replaceRows) {
      state.watchedPlaylists = (snapshot.playlists || []).map(watchlistEntryFromServer);
      state.watchlistsDirty = false;
      if ($("#watchlist-interval")) {
        $("#watchlist-interval").value = String(snapshot.interval_minutes ?? 0);
      }
      if ($("#watchlist-rights-confirmed")) {
        $("#watchlist-rights-confirmed").checked = Boolean(snapshot.rights_confirmed);
      }
      renderWatchlists();
    } else {
      renderWatchlistTask();
      renderPlaylistInspector();
    }
  }

  async function loadWatchlists(replaceRows = false) {
    const { watchlists } = await request("/api/watchlists");
    applyWatchlistSnapshot(watchlists, { replaceRows });
    return watchlists;
  }

  async function saveWatchlists(showStatus = true) {
    const { watchlists } = await request("/api/watchlists/save", {
      method: "POST",
      body: JSON.stringify({
        playlists: state.watchedPlaylists.map((entry) => ({
          ...(entry.id ? { id: entry.id } : {}),
          name: entry.name.trim(),
          url: entry.url.trim(),
          folder: entry.folder.trim(),
          enabled: entry.enabled !== false,
          year_folders: entry.year_folders === true,
        })),
        interval_minutes: $("#watchlist-interval").value,
        rights_confirmed: $("#watchlist-rights-confirmed").checked,
      }),
    });
    applyWatchlistSnapshot(watchlists, { replaceRows: true });
    if (showStatus) setWatchlistsStatus(t("playlistsSaved"));
    return watchlists;
  }

  async function pollWatchlists(force = false) {
    if (state.watchlistPollingBusy) return;
    const dialogOpen = Boolean($("#settings-dialog")?.open);
    const playlistsOpen = Boolean($("#page-playlists") && !$("#page-playlists").classList.contains("hidden"));
    const running = state.watchlists?.task?.state === "running";
    if (!force && !dialogOpen && !playlistsOpen && !running) return;
    state.watchlistPollingBusy = true;
    try {
      const { watchlists } = await request("/api/watchlists");
      state.watchlists = watchlists;
      renderWatchlistTask();
      renderPlaylistInspector();
    } catch (_error) {
      // Keep the last status if a background poll briefly fails.
    } finally {
      state.watchlistPollingBusy = false;
    }
  }

  async function ensureWatchlistEntrySaved(entry) {
    if (state.watchlistsDirty || !entry.id) await saveWatchlists(false);
    const candidates = state.watchlists?.playlists || [];
    const entryUrl = entry.url.trim();
    return candidates.find((item) => item.id === entry.id)
      || candidates.find((item) => item.url === entryUrl)
      || null;
  }

  async function checkPlaylistEntry(entry) {
    const saved = await ensureWatchlistEntrySaved(entry);
    if (!saved?.id) {
      setWatchlistsStatus(t("playlistNeedsUrl"));
      return;
    }
    await checkWatchlists(saved.id);
  }

  async function selectPlaylistSongs(entry) {
    const saved = await ensureWatchlistEntrySaved(entry);
    if (!saved?.id) {
      setWatchlistsStatus(t("playlistNeedsUrl"));
      return;
    }
    state.playlistInspectorId = saved.id;
    if ($("#playlist-inspector")) $("#playlist-inspector").open = true;
    renderPlaylistInspector();
  }

  async function checkWatchlists(playlistId = "") {
    if (state.watchlistBusy) return;
    if (!state.watchedPlaylists.length) {
      setWatchlistsStatus(t("noWatchedPlaylists"));
      return;
    }
    if (state.watchlistsDirty) await saveWatchlists(false);
    if (!$("#watchlist-rights-confirmed").checked) {
      setWatchlistsStatus(t("watchlistRightsFirst"));
      return;
    }
    state.watchlistBusy = true;
    try {
      const { watchlists } = await request("/api/watchlists/check", {
        method: "POST",
        body: JSON.stringify({ id: playlistId }),
      });
      setWatchlistsStatus("");
      applyWatchlistSnapshot(watchlists);
      pollWatchlists(true).catch(() => {});
    } catch (error) {
      setWatchlistsStatus(error.message);
    } finally {
      state.watchlistBusy = false;
      renderWatchlistTask();
    }
  }

  async function stopWatchlists() {
    try {
      const { watchlists } = await request("/api/watchlists/stop", {
        method: "POST",
        body: "{}",
      });
      applyWatchlistSnapshot(watchlists);
      setWatchlistsStatus(t("watchlistTaskCancelled"));
    } catch (error) {
      setWatchlistsStatus(error.message);
    }
  }

  async function organizeWholeLibraryByYear() {
    const directory = $("#output-directory").value.trim();
    if (!directory) return message(t("chooseFolderFirst"), "error");
    if (!window.confirm(t("organizeLibraryByYearConfirm"))) return;
    try {
      const { result, watchlists } = await request("/api/library/organize-by-year", {
        method: "POST",
        body: JSON.stringify({ directory }),
      });
      applyWatchlistSnapshot(watchlists);
      let text = t("organizeByYearNothing");
      if (result.moved) {
        const years = Object.entries(result.by_year || {})
          .map(([year, count]) => `${year} (${count})`)
          .join(", ");
        text = t("organizeByYearDone").replace("{moved}", result.moved).replace("{years}", years);
      }
      message(text, result.moved ? "success" : "");
      await loadHistory();
    } catch (error) {
      message(error.message, "error");
    }
  }

  async function organizePlaylistByYear(entry) {
    if (!entry.id) return;
    if (!window.confirm(t("organizeByYearConfirm"))) return;
    setWatchlistsStatus("…");
    try {
      const { result, watchlists } = await request("/api/watchlists/organize-by-year", {
        method: "POST",
        body: JSON.stringify({ id: entry.id }),
      });
      applyWatchlistSnapshot(watchlists);
      let statusText = t("organizeByYearNothing");
      if (result.moved) {
        const years = Object.entries(result.by_year || {})
          .map(([year, count]) => `${year} (${count})`)
          .join(", ");
        statusText = t("organizeByYearDone")
          .replace("{moved}", result.moved)
          .replace("{years}", years);
      }
      if (result.rekordbox?.message) statusText += ` · Rekordbox: ${result.rekordbox.message}`;
      setWatchlistsStatus(statusText);
      await loadHistory();
    } catch (error) {
      setWatchlistsStatus(error.message);
    }
  }

  async function syncRekordboxPlaylist(entry) {
    if (!entry.id) return;
    setWatchlistsStatus(t("playlistStatusChecking"));
    try {
      const { result, watchlists } = await request("/api/watchlists/rekordbox-sync", {
        method: "POST",
        body: JSON.stringify({ id: entry.id }),
      });
      applyWatchlistSnapshot(watchlists);
      setWatchlistsStatus(`Rekordbox: ${result.message || result.status || ""}`);
    } catch (error) {
      setWatchlistsStatus(error.message);
    }
  }

  function addWatchlist() {
    const url = $("#watchlist-url").value.trim();
    if (!url) {
      setWatchlistsStatus(t("playlistNeedsUrl"));
      return;
    }
    state.watchedPlaylists.push({
      _key: nextWatchlistKey(),
      id: "",
      name: $("#watchlist-name").value.trim(),
      url,
      folder: $("#watchlist-folder").value.trim(),
      enabled: true,
      year_folders: false,
    });
    $("#watchlist-url").value = "";
    $("#watchlist-name").value = "";
    $("#watchlist-folder").value = "";
    markWatchlistsDirty();
    setWatchlistsStatus("");
    renderWatchlists();
  }

  async function initialize() {
    try {
      const { settings } = await request("/api/config");
      $("#output-directory").value = settings.download_dir;
      $("#inbox-folder").value = settings.inbox_folder || "_inbox";
      $("#audio-format").value = settings.audio_format || "mp3";
      $("#update-repository").value = settings.github_repository || "";
      $("#youtube-browser").value = settings.youtube_browser || "";
      if ($("#rbsync-command")) $("#rbsync-command").value = settings.rbsync_command || "";
      ["year-folders", "year-month-folders", "rekordbox-playlist", "extract-suggested-stems", "rekordbox-sync-enabled", "rbsync-allow-untested"].forEach((id) => {
        const key = id.replaceAll("-", "_");
        if (settings[key] !== undefined) $("#" + id).checked = settings[key] === "true";
      });
      restoreHistoryInfo(settings.history_info);
      applyLanguage(settings.language || "en");
    } catch (error) {
      message(error.message, "error");
    }
    try {
      await loadWatchlists(true);
    } catch (error) {
      message(error.message, "error");
    }
    globalThis.MusicSettings.initialize({
      save: async () => {
        await savePreferences(false);
        if (state.watchlistsDirty) await saveWatchlists(false);
      },
      savedText: () => t("settingsSaved"),
      onPageChange: (section) => {
        if (section === "playlists") loadWatchlists(false).catch(() => {});
      },
    });
    $("#settings-button").addEventListener("click", () => { loadWatchlists(false).catch(() => {}); });
    $("#add-watchlist").addEventListener("click", addWatchlist);
    $("#save-watchlists").addEventListener("click", () => {
      saveWatchlists(true).catch((error) => setWatchlistsStatus(error.message));
    });
    $("#check-watchlists").addEventListener("click", () => {
      checkWatchlists().catch((error) => setWatchlistsStatus(error.message));
    });
    $("#stop-watchlists").addEventListener("click", () => {
      stopWatchlists().catch((error) => setWatchlistsStatus(error.message));
    });
    $("#playlist-song-search").addEventListener("input", renderPlaylistInspector);
    $("#playlist-song-sort").addEventListener("change", renderPlaylistInspector);
    $("#watchlist-search").addEventListener("input", renderWatchlists);
    $("#watchlist-sort").addEventListener("change", renderWatchlists);
    $("#expand-playlists").addEventListener("click", () => setAllPlaylistSectionsOpen(true));
    $("#collapse-playlists").addEventListener("click", () => setAllPlaylistSectionsOpen(false));
    $("#organize-library-by-year").addEventListener("click", () => {
      organizeWholeLibraryByYear().catch((error) => message(error.message, "error"));
    });
    $("#watchlist-url").addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); addWatchlist(); }
    });
    $("#watchlist-interval").addEventListener("input", markWatchlistsDirty);
    $("#watchlist-interval").addEventListener("change", markWatchlistsDirty);
    $("#watchlist-rights-confirmed").addEventListener("change", markWatchlistsDirty);
    state.watchlistPolling = window.setInterval(() => {
      pollWatchlists().catch(() => {});
    }, 1500);
    $("#cancel-locate").addEventListener("click", () => $("#locate-dialog").close());
    $("#save-locate").addEventListener("click", relinkFile);
    ["year-folders", "year-month-folders", "rekordbox-playlist", "extract-suggested-stems", "youtube-browser", "rekordbox-sync-enabled", "rbsync-allow-untested"].forEach((id) => {
      $("#" + id).addEventListener("change", () => {
        if (id === "year-folders" && $("#year-folders").checked) $("#year-month-folders").checked = false;
        if (id === "year-month-folders" && $("#year-month-folders").checked) $("#year-folders").checked = false;
        savePreferences(false).catch((error) => message(error.message, "error"));
      });
    });
    $("#rbsync-command").addEventListener("change", () => savePreferences(false).catch((error) => message(error.message, "error")));
    sourceCards.forEach((card) => card.addEventListener("click", () => setSource(card.dataset.source)));
    $("#song-file").addEventListener("change", readSongFile);
    $("#spotify-import-file").addEventListener("change", readSpotifyImport);
    $("#preview-url-button").addEventListener("click", () => previewTracks(state.source));
    $("#preview-text-button").addEventListener("click", () => previewTracks(
      "text", $("#song-list").value, state.importFilename
    ));
    $("#search-button").addEventListener("click", searchYouTube);
    $("#search-artist").addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); searchYouTube(); }
    });
    $("#search-title").addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); searchYouTube(); }
    });
    $("#search-artist").addEventListener("input", invalidateSearch);
    $("#search-title").addEventListener("input", invalidateSearch);
    $("#source-url").addEventListener("input", () => {
      invalidatePreview();
      updatePlaylistFolderOption();
    });
    $("#source-url").addEventListener("change", () => {
      invalidatePreview();
      updatePlaylistFolderOption();
    });
    $("#download-type").addEventListener("change", updatePlaylistFolderOption);
    $("#single-folder").addEventListener("change", updatePlaylistFolderOption);
    $("#source-url").addEventListener("paste", (event) => {
      const pasted = String(event.clipboardData ? event.clipboardData.getData("text") : "").trim();
      window.setTimeout(() => {
        queueOrStartPastedUrl(($("#source-url").value.trim() || pasted));
      }, 0);
    });
    $("#select-all-tracks").addEventListener("click", () => {
      const selected = state.previewTracks.some((track) => track.included === false);
      state.previewTracks.forEach((track) => { track.included = selected; });
      renderPreview();
    });
    $("#download-form").addEventListener("submit", startDownload);
    $("#pause-download").addEventListener("click", () => controlJob("pause"));
    $("#resume-download").addEventListener("click", () => controlJob("resume"));
    $("#stop-download").addEventListener("click", requestStopDownload);
    $("#stop-download-main").addEventListener("click", requestStopDownload);
    $("#pick-folder").addEventListener("click", pickFolder);
    $("#save-folder").addEventListener("click", () => savePreferences(true).catch((error) => message(error.message, "error")));
    $("#language-select").addEventListener("change", (event) => {
      applyLanguage(event.target.value);
      savePreferences(false).catch(() => {});
    });
    $("#audio-format").addEventListener("change", () => savePreferences(false).catch(() => {}));
    $("#scan-library").addEventListener("click", scanLibrary);
    $("#repair-library").addEventListener("click", () => startLibraryTask(true));
    $("#apply-metadata").addEventListener("click", applyMetadata);
    $("#metadata-select-all").addEventListener("change", selectAllMetadata);
    $("#metadata-proposals").addEventListener("change", updateMetadataSelection);
    $("#cancel-library-task").addEventListener("click", async () => {
      try { await request("/api/library/cancel", { method: "POST", body: "{}" }); }
      catch (error) { message(error.message, "error"); }
    });
    $("#close-tag-panel").addEventListener("click", () => $("#tag-panel").close());
    $("#inbox-folder").addEventListener("change", () => savePreferences(false).catch((error) => message(error.message, "error")));
    $("#player-toggle").addEventListener("click", () => {
      const audio = $("#audio-player");
      if (!audio.src) return;
      if (audio.paused) {
        audio.play().catch((error) => {
          setPlayerPlaybackState(false);
          message(error.message, "error");
        });
      } else {
        audio.pause();
      }
    });
    $("#player-song-select").addEventListener("change", (event) => {
      if (event.target.value) playDownloadedEntry(event.target.value);
    });
    $("#player-stop").addEventListener("click", stopPlayerPlayback);
    $("#player-previous").addEventListener("click", () => skipPlayerTrack(-1));
    $("#player-next").addEventListener("click", () => skipPlayerTrack(1));
    $("#player-volume").addEventListener("input", (event) => { $("#audio-player").volume = Number(event.target.value); });
    const audio = $("#audio-player");
    audio.addEventListener("timeupdate", updatePlayerProgress);
    audio.addEventListener("loadedmetadata", updatePlayerProgress);
    audio.addEventListener("durationchange", updatePlayerProgress);
    audio.addEventListener("seeked", updatePlayerProgress);
    $("#player-seek").addEventListener("input", (event) => {
      if (!Number.isFinite(audio.duration)) return;
      audio.currentTime = audio.duration * Number(event.target.value) / 100;
      updatePlayerProgress();
    });
    audio.addEventListener("play", () => setPlayerPlaybackState(true));
    audio.addEventListener("pause", () => setPlayerPlaybackState(false));
    audio.addEventListener("error", () => message(t("playError"), "error"));
    window.addEventListener("resize", drawPlayerWaveform);
    drawPlayerWaveform();
    $("#history-search").addEventListener("input", () => { state.historyPage = 0; renderHistory(); });
    $("#history-view").addEventListener("change", () => { state.historyPage = 0; renderHistory(); });
    $("#history-prev").addEventListener("click", () => { state.historyPage--; renderHistory(); });
    $("#history-next").addEventListener("click", () => { state.historyPage++; renderHistory(); });
    $("#history-archive-page").addEventListener("click", () => {
      const ids = filteredHistory().slice(state.historyPage * 25, (state.historyPage + 1) * 25)
        .filter((entry) => !entry.archived).map((entry) => entry.id);
      setArchived(ids, true);
    });
    $("#audio-player").addEventListener("ended", () => {
      if (state.queueIndex + 1 < state.queue.length) {
        state.queueIndex++;
        playCurrent();
      } else {
        updatePlayerControls();
        drawPlayerWaveform();
      }
    });
    $("#updates-button").addEventListener("click", () => { $("#settings-dialog").close(); showUpdates(); });
    $("#quit-button").addEventListener("click", () => quit().catch((error) => message(error.message, "error")));
    $("#close-update").addEventListener("click", () => $("#update-dialog").classList.remove("is-visible"));
    $("#install-update").addEventListener("click", installUpdate);
    $("#update-dialog").addEventListener("click", (event) => {
      if (event.target === $("#update-dialog")) $("#update-dialog").classList.remove("is-visible");
    });
    setSource("youtube");
    await loadHistory();
    try {
      const { task } = await request("/api/library/task");
      if (task) {
        $("#library-task").classList.remove("hidden");
        renderLibraryTask(task);
        if (task.state === "running") state.libraryPolling = window.setInterval(pollLibraryTask, 1000);
      }
    } catch (error) { message(error.message, "error"); }
  }

  document.addEventListener("DOMContentLoaded", initialize);
})();
