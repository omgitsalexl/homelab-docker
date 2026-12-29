import os
from pathlib import Path
from zipfile import ZipFile

library = Path(os.environ["FRITZING_PARTS"])
source = Path("/custom-parts")

for archive in source.rglob("*.fzpz"):
    print(f"Importing {archive.name}")

    with ZipFile(archive) as package:
        for entry in package.namelist():
            name = Path(entry).name

            if name.startswith("part.") and name.endswith(".fzp"):
                destination = (
                    library / "contrib" / name.removeprefix("part.")
                )

            elif name.startswith("svg.") and name.endswith(".svg"):
                _, view, filename = name.split(".", 2)

                if view not in {
                    "breadboard", "schematic", "pcb", "icon"
                }:
                    continue

                destination = (
                    library / "svg" / "contrib" / view / filename
                )

            else:
                continue

            destination.parent.mkdir(parents=True, exist_ok=True)

            data = package.read(entry)

            if destination.exists():
                if destination.read_bytes() != data:
                    raise RuntimeError(f"Part conflict: {destination}")
                continue

            destination.write_bytes(data)
            