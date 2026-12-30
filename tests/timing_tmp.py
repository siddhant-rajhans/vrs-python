# ruff: noqa
# fmt: off
"""Temporary, never part of a pull request: time per variant with a local SeqRepo, old against new single-residue reads."""
import random, re, statistics, tempfile, time
from pathlib import Path


def report(w):
    from biocommons.seqrepo import SeqRepo
    from ga4gh.vrs import dataproxy as d, models, normalize
    from ga4gh.vrs.extras.annotator.vcf import VcfAnnotator
    new_get = d.SequenceProxy.__getitem__
    def old_get(self, key):
        if isinstance(key, int): key = slice(key, key + 1)
        if key.step is not None: raise ValueError("Only contiguous sequence slices are supported")
        return self.dp.get_sequence(self.alias, key.start, key.stop)
    dp = d.SeqRepoDataProxy(SeqRepo("tests/data/seqrepo/latest")); reads = [0, 0]; raw = d.SeqRepoDataProxy._get_sequence
    def counted(self, *a, **k): r = raw(self, *a, **k); reads[0] += 1; reads[1] += len(r); return r
    d.SeqRepoDataProxy._get_sequence = counted
    AC = "SQ.IIB53T8CNeJJdUqzn9V_JnRtQadwWCbl"; s = dp.get_sequence("ga4gh:" + AC); rnd = random.Random(7)
    clean = lambda p: "N" not in s[p - 60:p + 60]
    def spots(n):
        out = set()
        while len(out) < n:
            p = rnd.randrange(100_000, len(s) - 100_000)
            if clean(p): out.add(p)
        return sorted(out)
    strs = [(m.start(), m.end(), len(m[1])) for m in re.finditer(r"([ACGT]{2,6}?)\1{9,}", s)]; rnd.shuffle(strs); strs = sorted(strs[:1500])
    other = lambda c: rnd.choice([x for x in "ACGT" if x != c])
    kinds = {
        "substitution": [(p, p + 1, other(s[p])) for p in spots(3000)],
        "one base deleted": [(p, p + 1, "") for p in spots(3000)],
        "one base inserted": [(p, p, rnd.choice("ACGT")) for p in spots(3000)],
        "one unit deleted in a repeat (10 or more units)": [(a + u * ((b - a) // u // 2), a + u * ((b - a) // u // 2) + u, "") for a, b, u in strs],
        "four Ns deleted in a gap of 60,000": [(7210, 7214, "")],
    }
    w(f"TIMING sequence of {len(s)} bases, {len(strs)} repeats, median length {statistics.median(b - a for a, b, _ in strs)}")
    def clear(): d._SeqRepoDataProxyBase.get_sequence.cache_clear()
    for name, vs in kinds.items():
        alleles = [models.Allele(location=models.SequenceLocation(sequenceReference=models.SequenceReference(refgetAccession=AC), start=a, end=b), state=models.LiteralSequenceExpression(sequence=q)) for a, b, q in vs]
        res, times, rd = {}, {"old": [], "new": []}, {}
        for r in range(5):
            for which in (("old", "new") if r % 2 == 0 else ("new", "old")):
                d.SequenceProxy.__getitem__ = old_get if which == "old" else new_get
                clear(); reads[:] = [0, 0]; t = time.perf_counter(); out = [normalize(a, dp) for a in alleles]; times[which].append(time.perf_counter() - t); rd[which] = tuple(reads)
                res[which] = [a.model_dump(exclude_none=True) for a in out]
        n = len(vs); o, k = (1e6 * statistics.median(times[x]) / n for x in ("old", "new"))
        w(f"TIMING {name:48s} n={n:5d} same={res['old'] == res['new']} us per variant {o:10.1f} -> {k:10.1f} ({o / k:6.2f}x) best {1e6 * min(times['old']) / n:10.1f} -> {1e6 * min(times['new']) / n:10.1f} reads {rd['old'][0] / n:9.2f} -> {rd['new'][0] / n:6.2f} bases {rd['old'][1] / n:9.0f} -> {rd['new'][1] / n:8.0f}")
    tmp = Path(tempfile.mkdtemp()); recs = []
    for p in spots(1000): recs.append((p, s[p - 1:p + 1], s[p - 1]))
    for p in spots(1000): recs.append((p, s[p - 1], s[p - 1] + rnd.choice("ACGT")))
    for a, b, u in strs[::3]: recs.append((a, s[a - 1:a + u], s[a - 1]))
    for p in spots(2000): recs.append((p + 1, s[p], other(s[p])))
    for title, rows in (("indels only", [r for r in recs if len(r[1]) != len(r[2])]), ("substitutions only", [r for r in recs if len(r[1]) == len(r[2])]), ("half substitutions, half indels", recs)):
        (tmp / "in.vcf").write_text("##fileformat=VCFv4.2\n##contig=<ID=chr19,length=58617616>\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n" + "".join(f"chr19\t{p}\t.\t{a}\t{b}\t.\t.\t.\n" for p, a, b in sorted(rows)))
        times, outs = {"old": [], "new": []}, {}
        for r in range(3):
            for which in (("old", "new") if r % 2 == 0 else ("new", "old")):
                d.SequenceProxy.__getitem__ = old_get if which == "old" else new_get
                clear(); t = time.perf_counter(); VcfAnnotator(dp).annotate(tmp / "in.vcf", tmp / "out.vcf", vrs_attributes=True); times[which].append(time.perf_counter() - t); outs[which] = (tmp / "out.vcf").read_text()
        n = len(rows); o, k = (1e6 * statistics.median(times[x]) / n for x in ("old", "new")); body = outs["new"].count("ga4gh:VA.")
        w(f"TIMING VCF annotation, {title:32s} n={n:5d} same={outs['old'] == outs['new']} ids={body} us per line {o:8.1f} -> {k:8.1f} ({o / k:5.2f}x)")
    d.SequenceProxy.__getitem__ = new_get; d.SeqRepoDataProxy._get_sequence = raw
