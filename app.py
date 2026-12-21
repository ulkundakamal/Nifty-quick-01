//@version=6
indicator("Nifty OI Strike Levels", overlay=true, max_lines_count=60, max_labels_count=60)

gD = "OI Data (কমা দিয়ে, strike ছোট থেকে বড়)"
strikesTxt = input.string("25350,25400,25450,25500,25550,25600,25650,25700,25750,25800,25850,25900", "Strikes", group=gD)
ceTxt = input.string("253435,1481480,1419860,7167550,9967230,33282600,18178290,22598680,11842805,20310160,9867715,15166905", "Call OI (CE OI)", group=gD)
peTxt = input.string("5957445,10805340,7366255,17371835,13067665,19924905,5511415,6082050,1952015,3887325,936780,1291420", "Put OI (PE OI)", group=gD)
maxPain = input.float(25600.0, "Max Pain (0 = বন্ধ)", group=gD)
priceOffset = input.float(0.0, "Chart Offset (Nifty spot চার্টে 0, GIFT Nifty হলে premium)", step=1.0, group=gD)

gS = "Strength"
strongPct = input.float(75.0, "STRONG যদি OI ≥ max এর %", minval=1.0, maxval=100.0, group=gS)
medPct = input.float(50.0, "MEDIUM যদি OI ≥ max এর %", minval=1.0, maxval=100.0, group=gS)
nearest = input.int(3, "প্রতি সাইডে কাছের কয়টা লেভেল", minval=1, maxval=12, group=gS)
showMedium = input.bool(true, "MEDIUM ও দেখাবে (বন্ধ করলে শুধু STRONG)", group=gS)

gV = "Display"
showLabels = input.bool(true, "Label দেখাবে", group=gV)
lineBars = input.int(120, "লাইনের দৈর্ঘ্য (bars)", minval=10, maxval=400, group=gV)
rightBars = input.int(6, "ডানে কতটা এগোবে (bars)", minval=0, maxval=30, group=gV)
labelSizeInput = input.string("Small", "Text Size", options=["Tiny", "Small", "Normal"], group=gV)
resColor = input.color(color.red, "Resistance", group=gV)
supColor = input.color(color.green, "Support", group=gV)
bothColor = input.color(color.orange, "ATM (দুই-ই)", group=gV)
painColor = input.color(color.purple, "Max Pain", group=gV)

f_size(string s) =>
    s == "Tiny" ? size.tiny : s == "Normal" ? size.normal : size.small

f_parse(string txt, int fillTo, bool dropBad) =>
    array<float> out = array.new_float()
    array<string> parts = str.split(txt, ",")
    for i = 0 to array.size(parts) - 1
        float v = str.tonumber(str.trim(array.get(parts, i)))
        if dropBad
            if not na(v) and v > 0
                array.push(out, v)
        else
            array.push(out, na(v) ? 0.0 : v)
    while array.size(out) < fillTo
        array.push(out, 0.0)
    out

f_sorted(array<float> src, array<int> idx) =>
    array<float> out = array.new_float()
    for k = 0 to array.size(idx) - 1
        array.push(out, array.get(src, array.get(idx, k)))
    out

f_lvl(float oi, float mx) =>
    float pct = mx > 0 ? oi / mx * 100.0 : 0.0
    pct >= strongPct ? 2 : pct >= medPct ? 1 : 0

f_name(int l) =>
    l == 2 ? "STRONG" : l == 1 ? "MEDIUM" : "WEAK"

f_oi(float v) =>
    v >= 10000000.0 ? str.tostring(v / 10000000.0, "0.00") + "Cr" : str.tostring(v / 100000.0, "0.0") + "L"

var array<float> kRaw = f_parse(strikesTxt, 0, true)
var int nK = array.size(kRaw)
var array<float> ceRaw = f_parse(ceTxt, nK, false)
var array<float> peRaw = f_parse(peTxt, nK, false)
var array<int> sIdx = array.sort_indices(kRaw)
var array<float> K = f_sorted(kRaw, sIdx)
var array<float> CE = f_sorted(ceRaw, sIdx)
var array<float> PE = f_sorted(peRaw, sIdx)
var float maxCE = nK > 0 ? array.max(CE) : 0.0
var float maxPE = nK > 0 ? array.max(PE) : 0.0

var array<line> lns = array.new_line()
var array<label> lbs = array.new_label()

int minLvl = showMedium ? 1 : 2

if barstate.islast and nK > 0
    while array.size(lns) > 0
        line.delete(array.pop(lns))
    while array.size(lbs) > 0
        label.delete(array.pop(lbs))

    float ref = close - priceOffset
    int atmI = 0
    float best = 1000000000.0
    for i = 0 to nK - 1
        float d = math.abs(array.get(K, i) - ref)
        if d < best
            best := d
            atmI := i

    array<bool> showR = array.new_bool(nK, false)
    array<bool> showS = array.new_bool(nK, false)

    int cnt = 0
    for i = atmI to nK - 1
        if cnt >= nearest
            break
        if f_lvl(array.get(CE, i), maxCE) >= minLvl
            array.set(showR, i, true)
            cnt += 1

    cnt := 0
    for i = atmI to 0
        if cnt >= nearest
            break
        if f_lvl(array.get(PE, i), maxPE) >= minLvl
            array.set(showS, i, true)
            cnt += 1

    int x1 = math.max(0, bar_index - lineBars)
    int x2 = bar_index + rightBars

    for i = 0 to nK - 1
        bool isR = array.get(showR, i)
        bool isS = array.get(showS, i)
        if isR or isS
            float k = array.get(K, i)
            float y = k + priceOffset
            int rl = isR ? f_lvl(array.get(CE, i), maxCE) : 0
            int sl = isS ? f_lvl(array.get(PE, i), maxPE) : 0
            int top = math.max(rl, sl)
            color c = isR and isS ? bothColor : isR ? resColor : supColor

            string txt = str.tostring(math.round(k))
            if isR
                txt += "  R " + f_name(rl) + " " + f_oi(array.get(CE, i))
            if isS
                txt += (isR ? "  |  " : "  ") + "S " + f_name(sl) + " " + f_oi(array.get(PE, i))

            line ln = line.new(x1, y, x2, y, xloc=xloc.bar_index, color=c, width=top == 2 ? 2 : 1, style=top == 2 ? line.style_solid : line.style_dashed)
            array.push(lns, ln)
            if showLabels
                label lb = label.new(x2, y, txt, xloc=xloc.bar_index, style=label.style_label_lower_right, color=color.new(c, 25), textcolor=color.white, size=f_size(labelSizeInput))
                array.push(lbs, lb)

    if maxPain > 0
        float yp = maxPain + priceOffset
        line lp = line.new(x1, yp, x2, yp, xloc=xloc.bar_index, color=painColor, width=1, style=line.style_dotted)
        array.push(lns, lp)
        if showLabels
            label lbp = label.new(x2, yp, "Max Pain " + str.tostring(math.round(maxPain)), xloc=xloc.bar_index, style=label.style_label_upper_right, color=color.new(painColor, 25), textcolor=color.white, size=f_size(labelSizeInput))
            array.push(lbs, lbp)
