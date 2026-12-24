import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type FamilyPreferences, type MeResponse } from "./api";

export type Lang = "de" | "en";

/** Plain-language texts of the family interface. German first: some users read only German. */
const TEXT = {
  appName: { de: "Mein Vermögen", en: "My wealth" },
  navOverview: { de: "Übersicht", en: "Overview" },
  navHoldings: { de: "Meine Anlagen", en: "My investments" },
  navDividends: { de: "Ausschüttungen", en: "Payouts" },
  navWatchlist: { de: "Merkliste", en: "Watchlist" },
  navGoal: { de: "Aufteilung", en: "My mix" },
  secGoal: { de: "Meine Aufteilung", en: "My mix" },
  secGoalHelp: { de: "Wie viel Sie in Aktien, Anleihen und Bargeld haben möchten.", en: "How much you would like in shares, bonds and cash." },
  goalIntroBeginner: {
    de: "Legen Sie fest, wie Ihr Geld verteilt sein soll. Aktien können stärker schwanken, bringen aber langfristig oft mehr. Bargeld und Anleihen sind ruhiger.",
    en: "Choose how your money should be split. Shares can swing more but often grow more over the long run. Cash and bonds are calmer.",
  },
  goalIntroExpert: {
    de: "Zielgewichte je Anlageklasse; Abweichungen werden gegen Ihre Bestände gerechnet.",
    en: "Target weights per asset class; drift is measured against your holdings.",
  },
  goalShares: { de: "Aktien und Fonds", en: "Shares and funds" },
  goalBonds: { de: "Anleihen", en: "Bonds" },
  goalCash: { de: "Bargeld", en: "Cash" },
  goalNow: { de: "heute", en: "now" },
  goalTarget: { de: "Ziel", en: "target" },
  goalTotal: { de: "Summe", en: "Total" },
  goalMustBe100: { de: "Die Summe muss genau 100 % ergeben.", en: "The total has to be exactly 100 %." },
  goalSave: { de: "Speichern", en: "Save" },
  goalSaved: { de: "Gespeichert.", en: "Saved." },
  goalStart: { de: "Tragen Sie ein, wie viel Prozent wohin sollen. Zusammen 100 %.", en: "Enter how many percent should go where. 100 % in total." },
  goalOnTrack: { de: "Ihre Aufteilung liegt nah am Ziel.", en: "Your mix is close to your goal." },
  goalMove: { de: "Um das Ziel zu erreichen, müssten Sie etwa", en: "To reach your goal you would move about" },
  goalFrom: { de: "von", en: "from" },
  goalTo: { de: "nach", en: "to" },
  goalNoteBeginner: { de: "Das ist nur ein Richtwert, nichts wird automatisch verkauft.", en: "This is only a guide; nothing is sold automatically." },
  navRisk: { de: "Risiko", en: "Risk" },
  secRisk: { de: "Was könnte schiefgehen?", en: "What could go wrong?" },
  secRiskHelp: { de: "Wo Ihr Geld liegt und was ein schlechter Markt bewirken würde.", en: "Where your money sits and what a bad market would do." },
  riskIntroBeginner: {
    de: "Hier sehen Sie, in welchen Ländern, Währungen und Branchen Ihr Geld steckt, und wie viel Sie bei einem schlechten Markt ungefähr verlieren würden. Das sind Schätzungen, keine Vorhersagen.",
    en: "Here you see which countries, currencies and industries your money is in, and roughly how much you would lose in a bad market. These are estimates, not predictions.",
  },
  riskIntroExpert: {
    de: "Exposure nach Durchschau der Fonds und einfache Schockszenarien auf den aktuellen Wert. Schätzung, keine Anlageberatung.",
    en: "Exposure after looking through funds, and simple shock scenarios on today's value. Estimate, not advice.",
  },
  riskWhere: { de: "Wo Ihr Geld steckt", en: "Where your money sits" },
  riskCurrency: { de: "Währung", en: "Currency" },
  riskCountry: { de: "Land", en: "Country" },
  riskSector: { de: "Branche", en: "Industry" },
  riskUnknown: { de: "Nicht zugeordnet", en: "Not classified" },
  riskOther: { de: "Sonstige", en: "Other" },
  riskNeedsData: { de: "Dafür braucht es Wertpapiere in Ihren Anlagen.", en: "This needs securities among your investments." },
  downTitle: { de: "Der Markt ist schon oft gefallen", en: "The market has fallen before" },
  downIntro: { de: "So tief lag der Weltmarkt (MSCI World) jeweils unter seinem bisherigen Höchststand. Das ist Geschichte, keine Vorhersage.", en: "How far the world market (MSCI World) sat below its earlier high. This is history, not a forecast." },
  downSince: { de: "Die Kurse beginnen {year}. Frühere Abstürze sind hier nicht zu sehen.", en: "The prices start in {year}. Earlier falls are not shown here." },
  downFall: { de: "{year}: Minus {depth}.", en: "{year}: down {depth}." },
  downBack: { de: "Nach {months} Monaten war der alte Höchststand wieder erreicht.", en: "The old high was back after {months} months." },
  downMoney: { de: "Bei Ihrem Geld heute wären das etwa {amount}.", en: "With your money today that would be about {amount}." },
  downNot: { de: "Der alte Höchststand ist noch nicht wieder erreicht.", en: "The old high has not been reached again yet." },
  fallQ: { de: "Welchen Rückgang könnten Sie aushalten?", en: "Which fall could you sit through?" },
  fallQHelp: { de: "Tippen Sie an, was Sie ruhig aussitzen würden. Die Beträge gelten für Ihr Geld heute.", en: "Tap the fall you could sit through calmly. The amounts are for your money today." },
  fallQSmall: { de: "Dann passt ein ruhiger Anteil an Anleihen oder Geld besser zu Ihnen. Sprechen Sie mit uns, bevor Sie etwas ändern.", en: "Then a calmer share of bonds or cash may suit you better. Talk to us before you change anything." },
  fallQBig: { de: "Ein solcher Rückgang wären etwa {amount}. Fällt der Markt so tief, ist Abwarten oft besser als Verkaufen.", en: "Such a fall would be about {amount}. If the market falls that far, waiting is often better than selling." },
  riskBad: { de: "Wenn der Markt fällt", en: "If the market falls" },
  riskMarket: { de: "Markt", en: "Market" },
  riskEp_gfc_2008: { de: "Finanzkrise 2008", en: "2008 financial crisis" },
  riskEp_covid_2020: { de: "Corona-Crash 2020", en: "Covid crash 2020" },
  riskEp_rates_2022: { de: "Zinsschock 2022", en: "2022 rate shock" },
  riskEp_tariffs_2025: { de: "Zoll-Ausverkauf 2025", en: "2025 tariff sell-off" },
  riskEp_mild: { de: "Ein gewöhnliches schlechtes Jahr", en: "An ordinary bad year" },
  riskLoss: { de: "ungefähr", en: "roughly" },
  riskDollar: { de: "Wenn der Dollar gegenüber dem Euro 10 % an Wert verliert", en: "If the dollar loses 10 % against the euro" },
  navLearn: { de: "Erklärt", en: "Explained" },
  textSize: { de: "Schriftgröße", en: "Text size" },
  navSettings: { de: "Einstellungen", en: "Settings" },
  logout: { de: "Abmelden", en: "Sign out" },
  loading: { de: "Lädt …", en: "Loading …" },
  failed: { de: "Das hat nicht geklappt. Bitte später erneut versuchen.", en: "That did not work. Please try again later." },
  alreadyListed: { de: "Diese Anlage steht schon in Ihrer Liste.", en: "This investment is already in your list." },
  save: { de: "Speichern", en: "Save" },
  add: { de: "Hinzufügen", en: "Add" },
  remove: { de: "Entfernen", en: "Remove" },
  alsoFromBank: { de: "Diese Anlage kommt auch von Ihrer Bank. Wir zählen sie nur einmal, mit dem Wert der Bank. Sie können diesen Eintrag entfernen.", en: "Your bank reports this investment too. It counts once, at the bank's value. You can remove this entry." },
  cancel: { de: "Abbrechen", en: "Cancel" },
  removeAsk: { de: "Wirklich entfernen?", en: "Really remove it?" },
  removeYes: { de: "Ja, entfernen", en: "Yes, remove" },
  dkbRemoveAsk: { de: "Ihre Zugangsdaten und alle Daten aus der DKB werden hier gelöscht. Bei der Bank ändert sich nichts.", en: "Your login and all data from DKB are deleted here. Nothing changes at the bank." },
  emptyDkbReady: { de: "Die DKB ist verbunden. Holen Sie jetzt Ihre Daten.", en: "DKB is connected. Now fetch your data." },
  next: { de: "Weiter", en: "Next" },
  back: { de: "Zurück", en: "Back" },
  finish: { de: "Fertig", en: "Done" },
  // wizard
  wizWelcome: { de: "Willkommen", en: "Welcome" },
  wizWelcomeText: {
    de: "In wenigen Schritten richten wir Ihre Übersicht ein. Sie können alles später ändern.",
    en: "We will set up your overview in a few steps. You can change everything later.",
  },
  wizLanguage: { de: "Welche Sprache möchten Sie?", en: "Which language do you prefer?" },
  wizBanks: { de: "Wo liegt Ihr Geld?", en: "Where is your money?" },
  wizBanksText: {
    de: "Wählen Sie Ihre Bank oder Ihren Broker. Das ist nur eine Auswahl; es wird nichts verbunden. Sie können es jederzeit ändern.",
    en: "Pick your bank or broker. This is only a choice; nothing is connected. You can change it any time.",
  },
  bankDkb: { de: "DKB", en: "DKB" },
  bankDkbD: { de: "Konto oder Depot bei der DKB.", en: "Account or securities account at DKB." },
  bankOther: { de: "Eine andere Bank oder ein anderer Broker", en: "Another bank or broker" },
  bankOtherD: { de: "Sie tragen Ihre Anlagen von Hand ein.", en: "You enter your investments by hand." },
  dkbTitle: { de: "DKB verbinden", en: "Connect DKB" },
  dkbIntro: {
    de: "Quantfolio liest nur Ihre Kontostände und Wertpapiere. Es kann nichts kaufen, verkaufen oder bezahlen. Ihre Zugangsdaten werden verschlüsselt gespeichert und nur für Ihren Abgleich verwendet. Beim Aktualisieren bestätigen Sie in Ihrer DKB-App.",
    en: "Quantfolio only reads your balances and securities. It cannot buy, sell or pay anything. Your login is stored encrypted and used only for your own update. When you update, you approve it in your DKB app.",
  },
  dkbUser: { de: "DKB-Anmeldename", en: "DKB username" },
  dkbPin: { de: "DKB-PIN", en: "DKB PIN" },
  dkbSave: { de: "Zugangsdaten speichern", en: "Save login" },
  dkbConnected: { de: "Mit der DKB verbunden.", en: "Connected to DKB." },
  dkbLast: { de: "Zuletzt aktualisiert:", en: "Last updated:" },
  dkbNever: { de: "Noch nicht aktualisiert.", en: "Not updated yet." },
  dkbUpdate: { de: "Jetzt aktualisieren", en: "Update now" },
  dkbRemove: { de: "Verbindung entfernen", en: "Remove connection" },
  dkbRemoved: { de: "Die Verbindung und Ihre Zugangsdaten wurden gelöscht.", en: "The connection and your login were deleted." },
  dkbWaiting: { de: "Bitte bestätigen Sie jetzt in Ihrer DKB-App.", en: "Please approve now in your DKB app." },
  dkbDone: { de: "Fertig. Ihre Daten sind aktuell.", en: "Done. Your data is up to date." },
  dkbNoDepot: { de: "Fast fertig: Ein Konto oder das Depot konnte nicht gelesen werden. Bitte aktualisieren Sie noch einmal.", en: "Almost done: an account or the investment account could not be read. Please update once more." },
  dkbCached: { de: "Heute schon aktualisiert. Ein neuer Abgleich ist morgen wieder möglich.", en: "Already updated today. You can update again tomorrow." },
  dkbFailed: { de: "Das hat nicht geklappt. Bitte entfernen Sie die Verbindung und geben Sie Anmeldename und PIN neu ein. Probieren Sie eine PIN nicht mehrmals hintereinander.", en: "That did not work. Please remove the connection and enter your username and PIN again. Do not try a PIN several times in a row." },
  dkbExpired: { de: "Es kam keine Bestätigung. Bitte versuchen Sie es erneut und bestätigen Sie schneller.", en: "No approval arrived. Please try again and approve sooner." },
  dkbManual: { de: "Ihr DKB-Konto verlangt ein anderes TAN-Verfahren. Bitte nutzen Sie die DKB-App zur Bestätigung.", en: "Your DKB account asks for another TAN method. Please use the DKB app to approve." },
  banksTitle: { de: "Meine Bank oder mein Broker", en: "My bank or broker" },
  wizSections: { de: "Was möchten Sie sehen?", en: "What would you like to see?" },
  wizSectionsText: { de: "Wählen Sie, was angezeigt wird. Die Übersicht ist immer dabei.", en: "Choose what is shown. The overview is always included." },
  wizFirst: { de: "Ihre erste Anlage", en: "Your first investment" },
  wizFirstText: {
    de: "Tragen Sie eine Anlage ein, die Sie besitzen. Das können Sie auch später tun.",
    en: "Enter something you own. You can also do this later.",
  },
  skip: { de: "Später", en: "Later" },
  // sections
  secOverview: { de: "Übersicht", en: "Overview" },
  secHoldings: { de: "Meine Anlagen", en: "My investments" },
  secDividends: { de: "Ausschüttungen (Dividenden)", en: "Payouts (dividends)" },
  secWatchlist: { de: "Merkliste", en: "Watchlist" },
  secLearn: { de: "Erklärt in einfachen Worten", en: "Explained in plain words" },
  secOverviewHelp: { de: "Wie viel ist alles zusammen wert?", en: "What is everything worth together?" },
  secHoldingsHelp: { de: "Was besitze ich und was ist es wert?", en: "What do I own and what is it worth?" },
  secDividendsHelp: { de: "Wann und wie viel Geld wird ausgezahlt?", en: "When and how much money is paid out?" },
  secWatchlistHelp: { de: "Anlagen, die ich im Auge behalten möchte.", en: "Investments I want to keep an eye on." },
  secLearnHelp: { de: "Fachwörter verständlich erklärt.", en: "Technical words made easy." },
  // overview
  totalValue: { de: "Gesamtwert", en: "Total value" },
  totalValueHelp: { de: "Alle Anlagen und Guthaben zum aktuellen Kurs.", en: "All investments and money in your accounts, at the current price." },
  invested: { de: "Eingezahlt", en: "Paid in" },
  gain: { de: "Gewinn oder Verlust", en: "Gain or loss" },
  gainHelp: { de: "Unterschied zwischen dem heutigen Wert Ihrer Anlagen und dem, was Sie dafür bezahlt haben. Guthaben zählt nicht mit.", en: "Difference between what your investments are worth today and what you paid for them. Money in the account is not counted." },
  gainUnknown: { de: "Nicht berechenbar: Für mindestens eine Anlage ist kein Kaufpreis bekannt.", en: "Cannot be calculated: at least one investment has no known purchase price." },
  cashInAccount: { de: "Guthaben auf dem Konto", en: "Money in the account" },
  wizDkbTitle: { de: "Ihre Bankdaten holen", en: "Bring in your bank data" },
  wizDkbText: { de: "Ihre Konten und Wertpapiere kommen direkt von der DKB. Sie können das auch später unter Einstellungen tun.", en: "Your accounts and securities come straight from DKB. You can also do this later under Settings." },
  split: { de: "Wie das Geld verteilt ist", en: "How the money is split" },
  emptyHoldings: { de: "Noch nichts eingetragen.", en: "Nothing entered yet." },
  addFirst: { de: "Erste Anlage eintragen", en: "Enter your first investment" },
  priceNote: { de: "Kurse können verzögert sein. Dies ist keine Anlageberatung.", en: "Prices may be delayed. This is not investment advice." },
  // holdings
  fName: { de: "Name", en: "Name" },
  fSuggest: { de: "Vorschläge", en: "Suggestions" },
  fNameHint: { de: "Name oder ISIN eintippen, z. B. Welt-ETF", en: "Type a name or ISIN, e.g. World ETF" },
  fTicker: { de: "Kürzel (Ticker)", en: "Symbol (ticker)" },
  fTickerHint: { de: "z. B. IWDA.AS", en: "e.g. IWDA.AS" },
  fQuantity: { de: "Anzahl", en: "Quantity" },
  fPrice: { de: "Kaufkurs pro Stück (€)", en: "Purchase price per unit (€)" },
  fType: { de: "Art", en: "Type" },
  typeStock: { de: "Aktie", en: "Stock" },
  typeEtf: { de: "ETF (Fonds)", en: "ETF (fund)" },
  typeOther: { de: "Sonstiges", en: "Other" },
  typeBonds: { de: "Anleihen", en: "Bonds" },
  typeMoneyMarket: { de: "Geldmarkt", en: "Money market" },
  typeCommodities: { de: "Gold und Rohstoffe", en: "Gold and commodities" },
  typeCrypto: { de: "Krypto", en: "Crypto" },
  typeRealEstate: { de: "Immobilien", en: "Real estate" },
  typeDerivatives: { de: "Derivate", en: "Derivatives" },
  colValue: { de: "Wert", en: "Value" },
  colQty: { de: "Anzahl", en: "Quantity" },
  // dividends
  nextPayout: { de: "Nächste Auszahlung", en: "Next payout" },
  receivedYear: { de: "Im letzten Jahr erhalten", en: "Received in the last year" },
  nextYear: { de: "Erwartet in den nächsten 12 Monaten", en: "Expected in the next 12 months" },
  noPayouts: { de: "Keine Auszahlungen in Sicht.", en: "No payouts in sight." },
  estimateNote: { de: "Schätzung, keine Steuerberatung.", en: "An estimate, not tax advice." },
  // watchlist
  watchEmpty: { de: "Die Merkliste ist leer.", en: "The watchlist is empty." },
  // settings
  language: { de: "Sprache", en: "Language" },
  sectionsTitle: { de: "Angezeigte Bereiche", en: "Sections shown" },
  saved: { de: "Gespeichert", en: "Saved" },
  // learn
  learnIntro: { de: "Kurz und ohne Fachchinesisch.", en: "Short and without jargon." },
  gEtfT: { de: "Was ist ein ETF?", en: "What is an ETF?" },
  gEtfD: {
    de: "Ein ETF ist ein Korb mit vielen Aktien auf einmal, zum Beispiel aus der ganzen Welt. Wer einen Anteil kauft, verteilt sein Geld automatisch auf viele Firmen. Das senkt das Risiko.",
    en: "An ETF is a basket holding many shares at once, for example from all over the world. Buying one share of it spreads your money over many companies automatically, which lowers risk.",
  },
  gDivT: { de: "Was ist eine Dividende?", en: "What is a dividend?" },
  gDivD: {
    de: "Manche Firmen zahlen einen Teil ihres Gewinns an die Besitzer aus. Das nennt man Dividende. Manche ETFs zahlen aus, andere legen das Geld selbst wieder an.",
    en: "Some companies pay part of their profit to their owners. That is a dividend. Some ETFs pay it out, others reinvest it for you.",
  },
  gRiskT: { de: "Kann der Wert fallen?", en: "Can the value fall?" },
  gRiskD: {
    de: "Ja. Kurse schwanken, manchmal um ein Fünftel oder mehr. Wer lange Zeit mitbringt und nicht in Panik verkauft, hat historisch meist gut abgeschnitten. Garantien gibt es nicht.",
    en: "Yes. Prices swing, sometimes by a fifth or more. People with a long horizon who do not sell in panic have historically done well, but there are no guarantees.",
  },
  gSpreadT: { de: "Warum nicht alles in eine Firma?", en: "Why not put everything into one company?" },
  gSpreadD: {
    de: "Geht diese eine Firma schlecht, ist viel Geld weg. Streut man auf viele Firmen und Länder, trifft ein einzelner Ausfall weniger.",
    en: "If that one company does badly, a lot of money is gone. Spread over many companies and countries, a single failure hurts less.",
  },
  gGainT: { de: "Gewinn ist nicht gleich Gewinn", en: "A gain is not yet a gain" },
  gGainD: {
    de: "Ein Plus auf dem Bildschirm ist erst echt, wenn man verkauft. Bei Verkauf kann Steuer anfallen. Die App rechnet nur grob und ersetzt keine Steuerberatung.",
    en: "A plus on screen only becomes real when you sell. Tax may apply then. The app only estimates and does not replace tax advice.",
  },
  // help page
  helpTitle: { de: "Hilfe: Was tun, wenn …", en: "Help: what to do if …" },
  helpPwT: { de: "… ich mein Passwort vergessen habe?", en: "… I forgot my password?" },
  helpPwD: {
    de: "Bitten Sie die Person, die Sie eingeladen hat, ein neues Passwort für Sie zu setzen. Danach sind alle Ihre Geräte abgemeldet, und die Anmeldung mit Fingerabdruck oder Gesicht muss neu eingerichtet werden.",
    en: "Ask the person who invited you to set a new password for you. After that all your devices are signed out, and fingerprint or face sign-in has to be set up again.",
  },
  helpPhoneT: { de: "… ich ein neues Handy habe?", en: "… I have a new phone?" },
  helpPhoneD: {
    de: "Melden Sie sich mit Benutzername und Passwort an. Öffnen Sie dann die Einstellungen (Zahnrad) und tippen Sie auf „Dieses Gerät hinzufügen“. Das alte Handy können Sie dort unter „Ihre Geräte“ entfernen.",
    en: "Sign in with your username and password. Then open Settings (the gear) and tap “Add this device”. You can remove the old phone there under “Your devices”.",
  },
  helpDkbT: { de: "… die DKB-Daten nicht aktuell sind?", en: "… the DKB data is out of date?" },
  helpDkbD: {
    de: "Die Daten werden nicht von allein geholt. Öffnen Sie die Einstellungen, tippen Sie bei „DKB verbinden“ auf „Jetzt aktualisieren“ und bestätigen Sie in Ihrer DKB-App. Wenn das nicht klappt, entfernen Sie die Verbindung und geben Sie Anmeldename und PIN neu ein. Probieren Sie eine PIN nicht mehrmals hintereinander, die Bank könnte den Zugang sperren.",
    en: "The data is not fetched by itself. Open Settings, under “Connect DKB” tap “Update now” and approve in your DKB app. If that does not work, remove the connection and enter username and PIN again. Do not try a PIN several times in a row; the bank may lock access.",
  },
  helpOutT: { de: "… ich plötzlich abgemeldet bin?", en: "… I am suddenly signed out?" },
  helpOutD: {
    de: "Das ist Absicht: Wird die App längere Zeit nicht benutzt, meldet sie Sie zu Ihrer Sicherheit ab. Melden Sie sich einfach wieder an.",
    en: "This is on purpose: if the app is not used for a while, it signs you out to keep you safe. Just sign in again.",
  },
  helpValueT: { de: "… ein Betrag anders ist als bei der Bank?", en: "… an amount differs from the bank’s?" },
  helpValueD: {
    de: "Kurse können verzögert sein, und die App zeigt den Stand der letzten Aktualisierung. Maßgeblich ist immer Ihre Bank.",
    en: "Prices may be delayed, and the app shows things as of the last update. Your bank’s figures are the ones that count.",
  },
  // invite page
  invTitle: { de: "Konto erstellen", en: "Create your account" },
  invText: {
    de: "Sie wurden eingeladen. Wählen Sie einen Benutzernamen und ein Passwort.",
    en: "You have been invited. Choose a username and a password.",
  },
  invUsername: { de: "Benutzername", en: "Username" },
  invPassword: { de: "Passwort (mindestens 8 Zeichen)", en: "Password (at least 8 characters)" },
  invShow: { de: "Anzeigen", en: "Show" },
  invHide: { de: "Verbergen", en: "Hide" },
  invCreate: { de: "Konto erstellen", en: "Create account" },
  invBad: {
    de: "Dieser Einladungslink ist ungültig, schon benutzt oder abgelaufen. Bitten Sie um einen neuen.",
    en: "This invite link is invalid, already used or expired. Please ask for a new one.",
  },
  invTaken: { de: "Dieser Benutzername ist schon vergeben. Bitte einen anderen wählen.", en: "That username is already taken. Please choose another." },
  invHave: { de: "Schon ein Konto? Anmelden", en: "Already have an account? Sign in" },
  // knowledge level
  lvlTitle: { de: "Wie vertraut sind Sie mit Geldanlage?", en: "How familiar are you with investing?" },
  lvlBeginner: { de: "Einsteiger", en: "Beginner" },
  lvlBeginnerD: { de: "Bitte alles einfach und in Worten erklären.", en: "Explain everything simply, in plain words." },
  lvlInformed: { de: "Mit Grundwissen", en: "Some knowledge" },
  lvlInformedD: { de: "Ich kenne ETFs und Aktien, ein paar Hinweise genügen.", en: "I know ETFs and stocks, a few hints are enough." },
  lvlExpert: { de: "Erfahren", en: "Experienced" },
  lvlExpertD: { de: "Zahlen und Fachbegriffe sind in Ordnung.", en: "Numbers and technical terms are fine." },
  // passkeys
  pkTitle: { de: "Anmelden mit Fingerabdruck oder Gesicht", en: "Sign in with fingerprint or face" },
  pkText: {
    de: "Kein Passwort mehr merken: Sie entsperren mit Fingerabdruck, Gesicht oder Bildschirmsperre. Das Passwort bleibt als Reserve.",
    en: "No password to remember: you unlock with fingerprint, face or screen lock. Your password stays as a backup.",
  },
  pkDevice: { de: "Gerät", en: "Device" },
  pkThisDevice: { de: "Dieses Gerät", en: "This device" },
  pkSetUp: { de: "Jetzt einrichten", en: "Set up now" },
  pkLater: { de: "Nicht jetzt", en: "Not now" },
  pkOk: { de: "Eingerichtet. Ab jetzt geht es ohne Passwort.", en: "Done. You can now sign in without a password." },
  pkFail: { de: "Das hat nicht geklappt. Bitte erneut versuchen.", en: "That did not work. Please try again." },
  pkListTitle: { de: "Ihre Geräte", en: "Your devices" },
  pkNone: { de: "Noch kein Gerät eingerichtet.", en: "No device set up yet." },
  pkAdd: { de: "Dieses Gerät hinzufügen", en: "Add this device" },
  pkSecond: {
    de: "Tipp: Richten Sie ein zweites Gerät ein, damit Sie nie ausgesperrt sind.",
    en: "Tip: set up a second device so you are never locked out.",
  },
  pkRemove: { de: "Entfernen", en: "Remove" },
  pkRemoveFail: { de: "Das Entfernen hat nicht geklappt. Bitte versuchen Sie es noch einmal.", en: "Removing it did not work. Please try again." },
} as const;

export type TextKey = keyof typeof TEXT;

export function translate(lang: Lang, key: TextKey): string {
  return TEXT[key][lang];
}

/** The signed-in user's role and preferences (one request, cached). */
export function useMe() {
  return useQuery({ queryKey: ["family-me"], queryFn: () => api<MeResponse>("/api/me"), retry: false, staleTime: 60_000 });
}

export function useT(): { t: (key: TextKey) => string; lang: Lang } {
  const { data } = useMe();
  const lang: Lang = data?.preferences.language === "de" ? "de" : "en";
  return { t: (key) => translate(lang, key), lang };
}

export function useSavePreferences() {
  const queryClient = useQueryClient();
  return async (patch: Partial<FamilyPreferences>) => {
    const next = await api<FamilyPreferences>("/api/me/preferences", { method: "PUT", body: JSON.stringify(patch) });
    queryClient.setQueryData<MeResponse>(["family-me"], (old) => (old ? { ...old, preferences: next } : old));
    return next;
  };
}
