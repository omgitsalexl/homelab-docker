import os
from pathlib import Path
from zipfile import ZipFile, BadZipFile

library = Path(os.environ["FRITZING_PARTS"])
source = Path("/custom-parts")

imported = 0
duplicates = 0
conflicts = 0
failed = 0

for archive in sorted(source.rglob("*")):
    if not archive.is_file() or archive.suffix.lower() != ".fzpz":
        continue

    try:
        pending = {}
        conflict = False

        with ZipFile(archive) as package:
            for entry in package.infolist():
                if entry.is_dir():
                    continue

                name = Path(entry.filename).name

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

                data = package.read(entry)

                if destination.exists():
                    if destination.read_bytes() != data:
                        print(f"[CONFLICT] {archive.name}")
                        print(f"           {destination}")
                        conflict = True
                        break
                    continue

                if destination in pending and pending[destination] != data:
                    print(f"[CONFLICT] {archive.name}")
                    conflict = True
                    break

                pending[destination] = data

        if conflict:
            conflicts += 1
            continue

        if not pending:
            duplicates += 1
            continue

        for destination, data in pending.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)

        print(f"[IMPORTED] {archive.name}")
        imported += 1

    except (BadZipFile, ValueError) as error:
        print(f"[ERROR] {archive.name}: {error}")
        failed += 1

print()
print("Fritzing import summary")
print("-----------------------")
print(f"Imported:   {imported}")
print(f"Duplicates: {duplicates}")
print(f"Conflicts:  {conflicts}")
print(f"Failed:     {failed}")

