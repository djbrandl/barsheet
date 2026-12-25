"""What fp, the desk and the runners share, each rule once. Everything here is standard library, reads no key and starts
nothing. It is imported one way by all of them, whatever folder they start in, so a process holds one copy of it:

    if (scripts := str(ROOT / "scripts")) not in sys.path:
        sys.path.insert(0, scripts)
    from film_production.core import requests_store

It never imports fp: a paid take is not lost when the ledger, or fp itself, does not read.

    base.py            refusals, the clock, the cross-process lock
    files.py           where a path that somebody wrote down leads, the one door to it; a file written whole or not at all;
                       the sha1 of a file, and those remembered for what is only shown
    requests_store.py  a paid request, jobs/<job>/take_N.json: its reader, its writer, its states
    money.py           what is spent: the ledger, the paid requests beside it, the take log
    kinds.py           the words of the platform: every kind of thing, its states, its fields, what can be done with it
    standing.py        the state each thing of a ledger is in, what is missing, what comes next
    model.py           the film's objects over the ledger's data: scene, shot, job, cast, place; who made each property; their brief
    cut.py             takes: which is picked, which job carries a shot, what stands, what a file holds and where it lies
    paid_model.py      the contract of a paid video model; paid.py lists them
    picture_model.py   the contract of a picture model, made here, by hand or by a provider; stills.py lists them
    sends.py           what leaves this PC for money: the providers, the keys, the bytes that were confirmed
"""
