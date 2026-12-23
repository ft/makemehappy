from makemehappy.combination import combination

def maker(name):
    def _maker(parents, output):
        from pathlib import Path
        from makemehappy.combination import CombinationOutput
        import makemehappy.utilities as mmh
        import os
        return CombinationOutput(mmh.cat, f"{name}.txt",
                                [ Path("system.yaml"),
                                  Path("system.py")])
    return _maker

combination('foobar', [], maker('foobar'))
combination('barbaz', [], maker('barbaz'))
