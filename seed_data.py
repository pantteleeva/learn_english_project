RULES = [
    ("ie", 1, "I перед E", "Обычно пишем «ie», но после буквы c — «ei» (i before e, except after c).", 1),
    ("silent_e", 4, "Немая e и суффиксы",
     "Немая e отпадает перед суффиксом на гласную (-ing) и сохраняется перед суффиксом на согласную (-ful, -ly, -ment).", 2),
    ("y_to_i", 4, "Y меняется на I",
     "После согласной y меняется на i перед суффиксом (-ness, -ed, -es, -ly, -ful, -er); перед -ing y остаётся.", 2),
    ("doubling", 3, "Удвоение согласной перед -ing и -ed",
     "Если ударение падает на последний слог с одной согласной после краткой гласной, согласная удваивается.", 2),
    ("no_doubling", 3, "Без удвоения в безударном слоге",
     "Если ударение не на последнем слоге, конечная согласная перед -ing/-ed не удваивается.", 3),
    ("double_words", 3, "Двойные согласные в словах", "В этих словах двойная согласная не выводится из правила: слово нужно запомнить.", 3),
    ("able_ible", 4, "Суффиксы -able и -ible",
     "-able чаще присоединяется к целому слову, -ible — к корню; чёткого правила нет, пары запоминают.", 2),
    ("ance_ence", 4, "Окончания -ance и -ence", "Выбор между -ance и -ence зависит от слова: пары запоминают.", 2),
    ("ous", 4, "Окончание -ous", "У прилагательных на -ous перед окончанием нередко стоят гласные: -ious, -eous.", 2),
    ("silent_cons", 2, "Непроизносимые согласные", "Одна из согласных в слове не произносится, но на письме сохраняется.", 2),
    ("c_g", 2, "Буквы C и G перед e, i, y", "Перед e, i, y буква c читается как [s], а g чаще как [dʒ].", 1),
    ("ph_gh", 2, "Звук [f]: ph и gh", "Звук [f] на письме передаётся сочетаниями ph и gh.", 1),
    ("tion_sion", 4, "Окончания -tion и -sion", "Окончания звучат похоже, но пишутся по-разному: -tion, -sion, -ssion.", 2),
    ("prefix", 3, "Приставка и корень",
     "При добавлении приставки буквы не теряются: если приставка кончается на ту же букву, что начинает корень, получается двойная.", 3),
    ("ei_exc", 5, "Исключения из правила i перед e", "В этих словах после согласной, не являющейся c, всё равно пишется «ei».", 3),
    ("homophones", 5, "Омофоны", "Слова звучат похоже, но пишутся и значат по-разному; выбор определяет контекст.", 2),
    ("tricky", 5, "Словарные слова с частыми ошибками", "Слова, в которых чаще всего ошибаются; их написание нужно запомнить.", 3),
    ("plurals", 4, "Множественное число",
     "После s, x, ch, sh добавляем -es; согласная + y даёт -ies; f/fe часто меняются на -ves; у некоторых слов на -o пишем -oes.", 1),
    ("er_or_ar", 1, "Окончания -ar, -or, -er", "В безударном слоге звук [ə] передаётся по-разному: grammar, doctor, teacher.", 2),
    ("tch_dge", 2, "Сочетания -tch и -dge", "После краткой гласной звук [tʃ] пишется -tch, а [dʒ] — -dge.", 2),
]
RULE_KEYS = [r[0] for r in RULES]

_W = {
    "ie": [
        ("bel[ie]ve", "verb", "верить", "/bɪˈliːv/", "beleive"),
        ("rec[ei]ve", "verb", "получать", "/rɪˈsiːv/", "recieve"),
        ("ach[ie]ve", "verb", "достигать", "/əˈtʃiːv/", "acheive"),
        ("f[ie]ld", "noun", "поле", "/fiːld/", "feild"),
        ("p[ie]ce", "noun", "кусок", "/piːs/", "peice"),
        ("c[ei]ling", "noun", "потолок", "/ˈsiːlɪŋ/", "cieling"),
        ("dec[ei]ve", "verb", "обманывать", "/dɪˈsiːv/", "decieve"),
        ("rel[ie]f", "noun", "облегчение", "/rɪˈliːf/", "releif"),
        ("th[ie]f", "noun", "вор", "/θiːf/", "theif"),
        ("br[ie]f", "adjective", "краткий", "/briːf/", "breif"),
        ("rec[ei]pt", "noun", "квитанция, чек", "/rɪˈsiːt/", "reciept"),
    ],
    "silent_e": [
        ("mak[i]ng", "verb", "делая, создавая (от make)", "/ˈmeɪkɪŋ/", "makeing"),
        ("hop[i]ng", "verb", "надеясь (от hope)", "/ˈhəʊpɪŋ/", "hopeing"),
        ("writ[i]ng", "noun", "написание, письмо (от write)", "/ˈraɪtɪŋ/", "writeing"),
        ("arriv[i]ng", "verb", "прибывая (от arrive)", "/əˈraɪvɪŋ/", "arriveing"),
        ("us[i]ng", "verb", "используя (от use)", "/ˈjuːzɪŋ/", "useing"),
        ("hop[e]ful", "adjective", "полный надежды", "/ˈhəʊpfl/", "hopful"),
        ("car[e]ful", "adjective", "осторожный", "/ˈkeəfl/", "carful"),
        ("lov[e]ly", "adjective", "прекрасный, милый", "/ˈlʌvli/", "lovly"),
        ("achiev[e]ment", "noun", "достижение", "/əˈtʃiːvmənt/", "achievment"),
        ("manag[e]ment", "noun", "управление", "/ˈmænɪdʒmənt/", "managment"),
    ],
    "y_to_i": [
        ("happ[i]ness", "noun", "счастье", "/ˈhæpinəs/", "happyness"),
        ("carr[ie]d", "verb", "нёс (от carry)", "/ˈkærid/", "carryed"),
        ("tr[ie]s", "verb", "пытается (от try)", "/traɪz/", "tryes"),
        ("eas[i]ly", "adverb", "легко", "/ˈiːzəli/", "easyly"),
        ("beaut[i]ful", "adjective", "красивый", "/ˈbjuːtɪfl/", "beautyful"),
        ("stud[ie]s", "noun", "учёба (мн. ч.)", "/ˈstʌdiz/", "studyes"),
        ("heav[ie]r", "adjective", "тяжелее", "/ˈheviə/", "heavyer"),
        ("luck[i]ly", "adverb", "к счастью", "/ˈlʌkɪli/", "luckyly"),
    ],
    "doubling": [
        ("sto[pp]ing", "verb", "останавливаясь (от stop)", "/ˈstɒpɪŋ/", "stoping"),
        ("begi[nn]ing", "noun", "начало", "/bɪˈɡɪnɪŋ/", "begining"),
        ("o[cc]urred", "verb", "произошёл (от occur)", "/əˈkɜːd/", "ocurred"),
        ("prefe[rr]ed", "verb", "предпочёл (от prefer)", "/prɪˈfɜːd/", "prefered"),
        ("ru[nn]ing", "noun", "бег", "/ˈrʌnɪŋ/", "runing"),
        ("swi[mm]ing", "noun", "плавание", "/ˈswɪmɪŋ/", "swiming"),
        ("sho[pp]ing", "noun", "покупки, шопинг", "/ˈʃɒpɪŋ/", "shoping"),
        ("forge[tt]ing", "verb", "забывая (от forget)", "/fəˈɡetɪŋ/", "forgeting"),
        ("commi[tt]ed", "verb", "совершил (от commit)", "/kəˈmɪtɪd/", "commited"),
        ("admi[tt]ed", "verb", "признал (от admit)", "/ədˈmɪtɪd/", "admited"),
    ],
    "no_doubling": [
        ("visi[t]ed", "verb", "посетил (от visit)", "/ˈvɪzɪtɪd/", "visitted"),
        ("liste[n]ed", "verb", "слушал (от listen)", "/ˈlɪsnd/", "listenned"),
        ("ope[n]ed", "verb", "открыл (от open)", "/ˈəʊpənd/", "openned"),
        ("offe[r]ed", "verb", "предложил (от offer)", "/ˈɒfəd/", "offerred"),
        ("develo[p]ing", "adjective", "развивающийся", "/dɪˈveləpɪŋ/", "developping"),
        ("happe[n]ed", "verb", "случился (от happen)", "/ˈhæpənd/", "happenned"),
    ],
    "double_words": [
        ("a[dd]ress", "noun", "адрес", "/əˈdres/", "adress"),
        ("su[cc]ess", "noun", "успех", "/səkˈses/", "sucess"),
        ("acco[mm]odate", "verb", "размещать, приспосабливать", "/əˈkɒmədeɪt/", "accomodate"),
        ("emba[rr]ass", "verb", "смущать", "/ɪmˈbærəs/", "embarass"),
        ("po[ss]ession", "noun", "владение", "/pəˈzeʃn/", "posession"),
        ("o[cc]asion", "noun", "случай, повод", "/əˈkeɪʒn/", "ocasion"),
        ("co[mm]ittee", "noun", "комитет", "/kəˈmɪti/", "comittee"),
        ("reco[mm]end", "verb", "рекомендовать", "/ˌrekəˈmend/", "recomend"),
        ("tomo[rr]ow", "adverb", "завтра", "/təˈmɒrəʊ/", "tommorow"),
        ("a[gg]ressive", "adjective", "агрессивный", "/əˈɡresɪv/", "agressive"),
    ],
    "able_ible": [
        ("comfort[a]ble", "adjective", "удобный", "/ˈkʌmftəbl/", "comfortible"),
        ("enjoy[a]ble", "adjective", "приятный", "/ɪnˈdʒɔɪəbl/", "enjoyible"),
        ("reli[a]ble", "adjective", "надёжный", "/rɪˈlaɪəbl/", "relyable"),
        ("accept[a]ble", "adjective", "приемлемый", "/əkˈseptəbl/", "acceptible"),
        ("poss[i]ble", "adjective", "возможный", "/ˈpɒsəbl/", "possable"),
        ("vis[i]ble", "adjective", "видимый", "/ˈvɪzəbl/", "visable"),
        ("terr[i]ble", "adjective", "ужасный", "/ˈterəbl/", "terrable"),
        ("respons[i]ble", "adjective", "ответственный", "/rɪˈspɒnsəbl/", "responsable"),
        ("incred[i]ble", "adjective", "невероятный", "/ɪnˈkredəbl/", "incredable"),
        ("avail[a]ble", "adjective", "доступный", "/əˈveɪləbl/", "availible"),
        ("sens[i]ble", "adjective", "разумный", "/ˈsensəbl/", "sensable"),
        ("flex[i]ble", "adjective", "гибкий", "/ˈfleksəbl/", "flexable"),
    ],
    "ance_ence": [
        ("import[a]nce", "noun", "важность", "/ɪmˈpɔːtns/", "importence"),
        ("differ[e]nce", "noun", "разница", "/ˈdɪfrəns/", "differance"),
        ("independ[e]nce", "noun", "независимость", "/ˌɪndɪˈpendəns/", "independance"),
        ("perform[a]nce", "noun", "выступление; производительность", "/pəˈfɔːməns/", "performence"),
        ("experi[e]nce", "noun", "опыт", "/ɪkˈspɪəriəns/", "experiance"),
        ("appear[a]nce", "noun", "внешность", "/əˈpɪərəns/", "appearence"),
        ("exist[e]nce", "noun", "существование", "/ɪɡˈzɪstəns/", "existance"),
        ("abs[e]nce", "noun", "отсутствие", "/ˈæbsəns/", "absance"),
        ("intellig[e]nce", "noun", "интеллект", "/ɪnˈtelɪdʒəns/", "intelligance"),
        ("sil[e]nce", "noun", "тишина", "/ˈsaɪləns/", "silance"),
        ("maint[e]nance", "noun", "обслуживание", "/ˈmeɪntənəns/", "maintainance"),
    ],
    "ous": [
        ("danger[ou]s", "adjective", "опасный", "/ˈdeɪndʒərəs/", "dangerus"),
        ("seri[o]us", "adjective", "серьёзный", "/ˈsɪəriəs/", "serius"),
        ("curi[o]us", "adjective", "любопытный", "/ˈkjʊəriəs/", "curius"),
        ("fam[o]us", "adjective", "известный", "/ˈfeɪməs/", "famus"),
        ("vari[o]us", "adjective", "разный", "/ˈveəriəs/", "varius"),
        ("obvi[o]us", "adjective", "очевидный", "/ˈɒbviəs/", "obvius"),
        ("nerv[o]us", "adjective", "нервный", "/ˈnɜːvəs/", "nervus"),
        ("enorm[o]us", "adjective", "огромный", "/ɪˈnɔːməs/", "enormus"),
        ("courag[e]ous", "adjective", "храбрый", "/kəˈreɪdʒəs/", "couragous"),
        ("relig[i]ous", "adjective", "религиозный", "/rɪˈlɪdʒəs/", "religous"),
        ("delic[i]ous", "adjective", "вкусный", "/dɪˈlɪʃəs/", "delicous"),
    ],
    "silent_cons": [
        ("[k]nife", "noun", "нож", "/naɪf/", "nife"),
        ("knowle[d]ge", "noun", "знание", "/ˈnɒlɪdʒ/", "knowlege"),
        ("[w]rong", "adjective", "неправильный", "/rɒŋ/", "rong"),
        ("lis[t]en", "verb", "слушать", "/ˈlɪsn/", "lisen"),
        ("cas[t]le", "noun", "замок", "/ˈkɑːsl/", "casle"),
        ("i[s]land", "noun", "остров", "/ˈaɪlənd/", "iland"),
        ("dou[b]t", "noun", "сомнение", "/daʊt/", "dout"),
        ("de[b]t", "noun", "долг", "/det/", "det"),
        ("We[d]nesday", "noun", "среда", "/ˈwenzdeɪ/", "Wensday"),
        ("Feb[r]uary", "noun", "февраль", "/ˈfebruəri/", "Febuary"),
        ("gover[n]ment", "noun", "правительство", "/ˈɡʌvənmənt/", "goverment"),
        ("[p]sychology", "noun", "психология", "/saɪˈkɒlədʒi/", "sychology"),
        ("thum[b]", "noun", "большой палец", "/θʌm/", "thum"),
    ],
    "c_g": [
        ("[c]ity", "noun", "город", "/ˈsɪti/", "sity"),
        ("[c]ycle", "noun", "цикл", "/ˈsaɪkl/", "sycle"),
        ("[g]entle", "adjective", "мягкий, нежный", "/ˈdʒentl/", "jentle"),
        ("ma[g]ic", "noun", "магия", "/ˈmædʒɪk/", "majic"),
        ("ener[g]y", "noun", "энергия", "/ˈenədʒi/", "enerjy"),
        ("[g]iant", "noun", "гигант", "/ˈdʒaɪənt/", "jiant"),
        ("[c]ircle", "noun", "круг", "/ˈsɜːkl/", "sircle"),
        ("pen[c]il", "noun", "карандаш", "/ˈpensl/", "pensil"),
        ("[g]iraffe", "noun", "жираф", "/dʒəˈrɑːf/", "jiraffe"),
        ("de[c]ide", "verb", "решать", "/dɪˈsaɪd/", "deside"),
    ],
    "ph_gh": [
        ("[ph]one", "noun", "телефон", "/fəʊn/", "fone"),
        ("[ph]oto", "noun", "фотография", "/ˈfəʊtəʊ/", "foto"),
        ("[ph]rase", "noun", "фраза", "/freɪz/", "frase"),
        ("[ph]ysics", "noun", "физика", "/ˈfɪzɪks/", "fisics"),
        ("al[ph]abet", "noun", "алфавит", "/ˈælfəbet/", "alfabet"),
        ("ele[ph]ant", "noun", "слон", "/ˈelɪfənt/", "elefant"),
        ("enou[gh]", "adverb", "достаточно", "/ɪˈnʌf/", "enuf"),
        ("tou[gh]", "adjective", "жёсткий, трудный", "/tʌf/", "tuf"),
        ("lau[gh]", "verb", "смеяться", "/lɑːf/", "laf"),
        ("cou[gh]", "noun", "кашель", "/kɒf/", "cof"),
    ],
    "tion_sion": [
        ("informa[t]ion", "noun", "информация", "/ˌɪnfəˈmeɪʃn/", "informasion"),
        ("educa[t]ion", "noun", "образование", "/ˌedʒuˈkeɪʃn/", "educasion"),
        ("situa[t]ion", "noun", "ситуация", "/ˌsɪtʃuˈeɪʃn/", "situasion"),
        ("conversa[t]ion", "noun", "разговор", "/ˌkɒnvəˈseɪʃn/", "conversasion"),
        ("deci[s]ion", "noun", "решение", "/dɪˈsɪʒn/", "decition"),
        ("discu[ss]ion", "noun", "обсуждение", "/dɪˈskʌʃn/", "discusion"),
        ("permi[ss]ion", "noun", "разрешение", "/pəˈmɪʃn/", "permition"),
        ("televi[s]ion", "noun", "телевидение", "/ˈtelɪvɪʒn/", "televition"),
        ("conclu[s]ion", "noun", "вывод", "/kənˈkluːʒn/", "conclution"),
        ("confu[s]ion", "noun", "путаница", "/kənˈfjuːʒn/", "confution"),
    ],
    "prefix": [
        ("mi[ss]pell", "verb", "писать с ошибкой", "/ˌmɪsˈspel/", "mispell"),
        ("u[nn]atural", "adjective", "неестественный", "/ʌnˈnætʃrəl/", "unatural"),
        ("di[ss]atisfied", "adjective", "недовольный", "/dɪsˈsætɪsfaɪd/", "disatisfied"),
        ("i[rr]egular", "adjective", "нерегулярный", "/ɪˈreɡjələ/", "iregular"),
        ("i[mm]ediately", "adverb", "немедленно", "/ɪˈmiːdiətli/", "imediately"),
        ("i[ll]egal", "adjective", "незаконный", "/ɪˈliːɡl/", "ilegal"),
        ("i[rr]elevant", "adjective", "неуместный", "/ɪˈreləvənt/", "irelevant"),
        ("u[nn]ecessary", "adjective", "ненужный", "/ʌnˈnesəsəri/", "unecessary"),
        ("disa[pp]ear", "verb", "исчезать", "/ˌdɪsəˈpɪə/", "dissapear"),
    ],
    "ei_exc": [
        ("w[ei]rd", "adjective", "странный", "/wɪəd/", "wierd"),
        ("for[ei]gn", "adjective", "иностранный", "/ˈfɒrən/", "foriegn"),
        ("h[ei]ght", "noun", "высота", "/haɪt/", "hieght"),
        ("l[ei]sure", "noun", "досуг", "/ˈleʒə/", "liesure"),
        ("s[ei]ze", "verb", "схватить", "/siːz/", "sieze"),
        ("n[ei]ghbour", "noun", "сосед (брит.; амер. neighbor)", "/ˈneɪbə/", "nieghbour"),
        ("th[ei]r", "pronoun", "их", "/ðeə/", "thier"),
        ("[ei]ther", "other", "любой из двух", "/ˈaɪðə/", "iether"),
        ("w[ei]ght", "noun", "вес", "/weɪt/", "wieght"),
    ],
    "homophones": [
        ("weather", "noun", "погода", "/ˈweðə/", None),
        ("whether", "conjunction", "ли (союз)", "/ˈweðə/", None),
        ("affect", "verb", "влиять", "/əˈfekt/", None),
        ("effect", "noun", "эффект, влияние", "/ɪˈfekt/", None),
        ("principal", "noun", "директор школы", "/ˈprɪnsəpl/", None),
        ("principle", "noun", "принцип", "/ˈprɪnsəpl/", None),
        ("accept", "verb", "принимать", "/əkˈsept/", None),
        ("except", "preposition", "кроме", "/ɪkˈsept/", None),
        ("quiet", "adjective", "тихий", "/ˈkwaɪət/", None),
        ("quite", "adverb", "довольно", "/kwaɪt/", None),
        ("lose", "verb", "терять", "/luːz/", None),
        ("loose", "adjective", "свободный, незатянутый", "/luːs/", None),
        ("there", "adverb", "там", "/ðeə/", None),
        ("too", "adverb", "тоже, слишком", "/tuː/", None),
        ("two", "other", "два", "/tuː/", None),
    ],
    "tricky": [
        ("r[h]ythm", "noun", "ритм", "/ˈrɪðəm/", "rythm"),
        ("colle[a]gue", "noun", "коллега", "/ˈkɒliːɡ/", "collegue"),
        ("con[s]cience", "noun", "совесть", "/ˈkɒnʃəns/", "concience"),
        ("con[s]cious", "adjective", "сознающий", "/ˈkɒnʃəs/", "concious"),
        ("defin[i]tely", "adverb", "определённо", "/ˈdefɪnətli/", "definately"),
        ("sep[a]rate", "adjective", "отдельный", "/ˈseprət/", "seperate"),
        ("nece[ss]ary", "adjective", "необходимый", "/ˈnesəsəri/", "neccesary"),
        ("enviro[n]ment", "noun", "окружающая среда", "/ɪnˈvaɪrənmənt/", "enviroment"),
        ("g[u]arantee", "noun", "гарантия", "/ˌɡærənˈtiː/", "garantee"),
        ("lib[r]ary", "noun", "библиотека", "/ˈlaɪbrəri/", "libary"),
        ("privilege", "noun", "привилегия", "/ˈprɪvəlɪdʒ/", "priviledge"),
        ("rest[a]urant", "noun", "ресторан", "/ˈrestrɒnt/", "resturant"),
        ("int[e]resting", "adjective", "интересный", "/ˈɪntrəstɪŋ/", "intresting"),
        ("veg[e]table", "noun", "овощ", "/ˈvedʒtəbl/", "vegatable"),
    ],
    "plurals": [
        ("box[e]s", "noun", "коробки", "/ˈbɒksɪz/", "boxs"),
        ("church[e]s", "noun", "церкви", "/ˈtʃɜːtʃɪz/", "churchs"),
        ("bab[ie]s", "noun", "младенцы", "/ˈbeɪbiz/", "babys"),
        ("kni[v]es", "noun", "ножи", "/naɪvz/", "knifes"),
        ("lea[v]es", "noun", "листья", "/liːvz/", "leafs"),
        ("wol[v]es", "noun", "волки", "/wʊlvz/", "wolfs"),
        ("potato[e]s", "noun", "картофелины", "/pəˈteɪtəʊz/", "potatos"),
        ("hero[e]s", "noun", "герои", "/ˈhɪərəʊz/", "heros"),
        ("countr[ie]s", "noun", "страны", "/ˈkʌntriz/", "countrys"),
        ("stor[ie]s", "noun", "истории", "/ˈstɔːriz/", "storys"),
        ("glass[e]s", "noun", "стаканы, очки", "/ˈɡlɑːsɪz/", "glasss"),
        ("bus[e]s", "noun", "автобусы", "/ˈbʌsɪz/", "buss"),
    ],
    "er_or_ar": [
        ("gramm[a]r", "noun", "грамматика", "/ˈɡræmə/", "grammer"),
        ("calend[a]r", "noun", "календарь", "/ˈkælɪndə/", "calender"),
        ("popul[a]r", "adjective", "популярный", "/ˈpɒpjələ/", "populer"),
        ("regul[a]r", "adjective", "регулярный", "/ˈreɡjələ/", "reguler"),
        ("simil[a]r", "adjective", "похожий", "/ˈsɪmələ/", "similer"),
        ("doct[o]r", "noun", "врач", "/ˈdɒktə/", "docter"),
        ("profess[o]r", "noun", "профессор", "/prəˈfesə/", "professer"),
        ("visit[o]r", "noun", "посетитель", "/ˈvɪzɪtə/", "visiter"),
    ],
    "tch_dge": [
        ("ca[t]ch", "verb", "ловить", "/kætʃ/", "cach"),
        ("ki[t]chen", "noun", "кухня", "/ˈkɪtʃɪn/", "kichen"),
        ("wa[t]ch", "verb", "смотреть; часы", "/wɒtʃ/", "wach"),
        ("bri[d]ge", "noun", "мост", "/brɪdʒ/", "brige"),
        ("ju[d]ge", "noun", "судья", "/dʒʌdʒ/", "juge"),
        ("ba[d]ge", "noun", "значок", "/bædʒ/", "bage"),
        ("fri[d]ge", "noun", "холодильник", "/frɪdʒ/", "frige"),
        ("pi[t]ch", "noun", "площадка", "/pɪtʃ/", "pich"),
        ("e[d]ge", "noun", "край", "/edʒ/", "ege"),
    ],
}

HOMOPHONE_TASKS = [
    ("The ___ is sunny today.", "weather", "whether", "weather", "weather — погода, whether — «ли»."),
    ("I don't know ___ he will come.", "weather", "whether", "whether", "whether — «ли» в косвенном вопросе."),
    ("The medicine had a strong ___ on him.", "affect", "effect", "effect", "effect — существительное (эффект), affect — глагол (влиять)."),
    ("Bad news can ___ your mood.", "affect", "effect", "affect", "affect — глагол «влиять»."),
    ("She is the school ___.", "principal", "principle", "principal", "principal — директор школы, principle — принцип."),
    ("It is a matter of ___.", "principal", "principle", "principle", "principle — принцип."),
    ("Everyone came ___ Tom.", "accept", "except", "except", "except — «кроме», accept — «принимать»."),
    ("Please ___ my apology.", "accept", "except", "accept", "accept — «принимать»."),
    ("Please be ___ in the library.", "quiet", "quite", "quiet", "quiet — тихий, quite — довольно."),
    ("The film was ___ good.", "quiet", "quite", "quite", "quite — «довольно», усиливает прилагательное."),
    ("Don't ___ your keys.", "lose", "loose", "lose", "lose — глагол «терять»."),
    ("These trousers are too ___.", "lose", "loose", "loose", "loose — прилагательное «свободный»."),
    ("They left ___ bags at home.", "their", "there", "their", "their — «их» (принадлежность)."),
    ("Put the book over ___.", "their", "there", "there", "there — «там»."),
    ("Is this ___ pen?", "your", "you're", "your", "your — «твой», you're = you are."),
    ("I think ___ right.", "your", "you're", "you're", "you're — сокращение от you are."),
    ("The dog wagged ___ tail.", "its", "it's", "its", "its — «его/её» (принадлежность), it's = it is."),
    ("___ raining outside.", "Its", "It's", "It's", "It's — сокращение от it is."),
    ("I have ___ brothers.", "too", "two", "two", "two — число 2, too — «тоже, слишком»."),
    ("She wants to come ___.", "too", "to", "too", "too — «тоже»."),
]

SAMPLE_TEXTS = [
    ("I beleive that we will recieve the answer tommorow.", [("beleive", "believe"), ("recieve", "receive"), ("tommorow", "tomorrow")]),
    ("It is definately a dangerus place, so be carful.", [("definately", "definitely"), ("dangerus", "dangerous"), ("carful", "careful")]),
    ("The goverment will discuss the new enviroment rules in Febuary.", [("goverment", "government"), ("enviroment", "environment"), ("Febuary", "February")]),
    ("The teacher was surprised by his absance and his poor performence.", [("absance", "absence"), ("performence", "performance")]),
    ("On Wensday we are going to the libary to study.", [("Wensday", "Wednesday"), ("libary", "library")]),
    ("We were runing to the kichen when the phone rang.", [("runing", "running"), ("kichen", "kitchen")]),
    ("The resturant was quite expensive, but the visiter liked the delicous food.", [("resturant", "restaurant"), ("visiter", "visitor"), ("delicous", "delicious")]),
    ("It is a beautyful city, and I bought a peice of cake there.", [("beautyful", "beautiful"), ("peice", "piece")]),
    ("I want to acheive my goal and feel real releif.", [("acheive", "achieve"), ("releif", "relief")]),
    ("He is a very curius boy, but sometimes he is nervus.", [("curius", "curious"), ("nervus", "nervous")]),
    ("She is intresting and has a great knowlege of history.", [("intresting", "interesting"), ("knowlege", "knowledge")]),
    ("We need to adress the problem with the new comittee.", [("adress", "address"), ("comittee", "committee")]),
    ("Everything in this text is written correctly.", []),
    ("My neighbour has a lovely garden and a big kitchen.", []),
]

STUDENT_PWD = "Student2026x"
USERS = [
    ("Администратор", "admin", "admin@example.com", 3, "Admin2026x", "active", False),
    ("Преподаватель Иванова", "prepod", "prepod@example.com", 2, "Prepod2026x", "active", False),
    ("Преподаватель Смирнов Алексей", "smirnov", "smirnov@example.com", 2, "Prepod2026x", "active", False),
    ("Ученик Петров", "user", "user@example.com", 1, "User2026x", "active", False),
    ("Сидорова Анна", "sidorova", "sidorova@example.com", 1, STUDENT_PWD, "active", False),
    ("Кузнецов Дмитрий", "kuznetsov", "kuznetsov@example.com", 1, STUDENT_PWD, "active", False),
    ("Морозова Елена", "morozova", "morozova@example.com", 1, STUDENT_PWD, "active", False),
    ("Волков Артём", "volkov", "volkov@example.com", 1, STUDENT_PWD, "active", False),
    ("Соколова Мария", "sokolova", "sokolova@example.com", 1, STUDENT_PWD, "active", False),
    ("Лебедев Иван", "lebedev", "lebedev@example.com", 1, STUDENT_PWD, "active", False),
    ("Козлова Ольга", "kozlova", "kozlova@example.com", 1, STUDENT_PWD, "active", False),
    ("Новиков Максим", "novikov", "novikov@example.com", 1, STUDENT_PWD, "active", False),
    ("Фёдорова Софья", "fedorova", "fedorova@example.com", 1, STUDENT_PWD, "active", False),
    ("Егоров Никита", "egorov", "egorov@example.com", 1, STUDENT_PWD, "active", False),
    ("Васильева Дарья", "vasilieva", "vasilieva@example.com", 1, STUDENT_PWD, "active", False),
    ("Ученик Заблокированный", "blocked", "blocked@example.com", 1, STUDENT_PWD, "blocked", False),
    ("Бывший ученик", "exstudent", "exstudent@example.com", 1, STUDENT_PWD, "active", True),
]

API_CACHE_SAMPLES = {
    "receive": ("verb", "To get or be given something."),
    "believe": ("verb", "To accept that something is true."),
    "library": ("noun", "A place where books are kept for reading or borrowing."),
    "knife": ("noun", "A tool with a sharp blade used for cutting."),
    "weather": ("noun", "The state of the atmosphere, such as temperature, wind and rain."),
}

TRASH_RULE = ("Устаревшее правило (в корзине)", 5, "Пример правила, перемещённого в корзину.")
TRASH_EXERCISES = [("choose", "recieve / receive", "receive", "Пример упражнения в корзине."),
                   ("fix_error", "wierd", "weird", "Пример упражнения в корзине.")]


def parse_marked(marked):
    if "[" not in marked:
        return marked, None, None
    a, b = marked.index("["), marked.index("]")
    hidden = marked[a + 1:b]
    return marked[:a] + hidden + marked[b + 1:], marked[:a] + "_" * len(hidden) + marked[b + 1:], hidden


def build_words():
    out = []
    for key in RULE_KEYS:
        for marked, pos, tr, ipa, wrong in _W[key]:
            word, mask, hidden = parse_marked(marked)
            out.append((word, pos, tr, ipa, wrong, mask, hidden, key))
    return out


def _difficulty(base, word):
    d = base + (1 if len(word) > 9 else 0) - (1 if len(word) <= 5 else 0)
    return max(1, min(3, d))


def build_exercises():
    base = {r[0]: r[4] for r in RULES}
    hint = {r[0]: r[3] for r in RULES}
    out = []
    for word, pos, tr, ipa, wrong, mask, hidden, key in build_words():
        if wrong is None:
            continue
        expl = f"{hint[key]} Правильно: {word}."
        d = _difficulty(base[key], word)
        if mask:
            out.append(("insert_letter", f"{mask} ({tr.split(' (')[0].split(';')[0]})", hidden, key, expl, d))
        a, b = (word, wrong) if sum(map(ord, word)) % 2 == 0 else (wrong, word)
        out.append(("choose", f"{a} / {b}", word, key, expl, d))
        out.append(("fix_error", wrong, word, key, expl, d))
    for sentence, o1, o2, ans, expl in HOMOPHONE_TASKS:
        out.append(("choose", f"{sentence}  {o1} / {o2}", ans, "homophones", expl, base["homophones"]))
    return out


if __name__ == "__main__":
    words = build_words()
    names = [w[0].lower() for w in words]
    assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]
    assert set(_W) == set(RULE_KEYS)
    for word, pos, tr, ipa, wrong, mask, hidden, key in words:
        assert pos in ("noun", "verb", "adjective", "adverb", "pronoun", "preposition", "conjunction", "interjection", "other"), word
        assert tr and ipa.startswith("/") and ipa.endswith("/"), word
        if wrong is not None:
            assert wrong.lower() != word.lower(), word
            assert wrong.lower() not in names, f"ошибка «{wrong}» совпадает с другим словом"
        if mask:
            assert mask.count("_") == len(hidden) and word.lower().count(hidden.lower()) >= 1, word
            assert mask.replace("_" * len(hidden), hidden) == word, word
    ex = build_exercises()
    assert len({(e[0], e[1]) for e in ex}) == len(ex), "дубликаты упражнений"
    for t, content, ans, key, expl, d in ex:
        assert t in ("insert_letter", "choose", "fix_error") and 1 <= d <= 3 and key in RULE_KEYS
        if t == "choose" and "___" not in content:
            assert ans in [x.strip() for x in content.split("/")] and len(content.split("/")) == 2, content
        if t == "choose" and "___" in content:
            opts = [x.strip() for x in content.split("  ")[-1].split("/")]
            assert ans in opts, content
    for sentence, o1, o2, ans, _ in HOMOPHONE_TASKS:
        assert "___" in sentence and ans in (o1, o2)
    wrong_to_right = {w[4]: w[0] for w in words if w[4]}
    for text, pairs in SAMPLE_TEXTS:
        for wr, rt in pairs:
            assert wr in text and wrong_to_right.get(wr) == rt, (text, wr, rt)
    logins = [u[1] for u in USERS]
    assert len(logins) == len(set(logins))
    from collections import Counter
    c = Counter(e[0] for e in ex)
    print(f"Правил: {len(RULES)}, слов: {len(words)}, упражнений: {len(ex)} {dict(c)}, пользователей: {len(USERS)}")
    print("Данные согласованы.")
