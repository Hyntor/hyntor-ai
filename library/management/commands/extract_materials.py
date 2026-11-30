"""Index materials that have no chunks yet (LIB-2, #22).

An upload indexes its own file, so this command exists for the materials that did not arrive that
way: the ones the seed registers, anything uploaded before extraction was built, and files whose
parser has since improved.

    python manage.py extract_materials              # every pending material
    python manage.py extract_materials --failed     # retry the ones that failed before
    python manage.py extract_materials --all        # re-index everything, chunks replaced
    python manage.py extract_materials --course 3   # one course only

Safe to run repeatedly: indexing a material replaces its chunks rather than adding more.
"""

from django.core.management.base import BaseCommand

from library import extraction
from library.models import ExtractionStatus, Material


class Command(BaseCommand):
    help = "Read the text out of uploaded materials and split it into chunks for the tutor."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--failed",
            action="store_true",
            help="Include materials that failed before, to retry them.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Re-index every material, including ones already indexed.",
        )
        parser.add_argument("--course", type=int, help="Limit to one course id.")

    def handle(self, *args, **options) -> None:
        # Removed materials are never read again (E3), whatever the flags say.
        materials = Material.objects.filter(removed_at__isnull=True).select_related("course")

        if options["course"]:
            materials = materials.filter(course_id=options["course"])

        if not options["all"]:
            wanted = [ExtractionStatus.PENDING]
            if options["failed"]:
                wanted.append(ExtractionStatus.FAILED)
            materials = materials.filter(extraction_status__in=wanted)

        indexed = failed = 0
        for material in materials.order_by("pk"):
            if extraction.try_index(material):
                indexed += 1
                chunks = material.chunks.count()
                self.stdout.write(f"  indexed  {material.course.code:12} {material.title}  ({chunks} chunks)")
            else:
                failed += 1
                # try_index logs why; repeat it here so someone running the command by hand sees it.
                self.stdout.write(
                    self.style.WARNING(f"  failed   {material.course.code:12} {material.title}")
                )

        if not indexed and not failed:
            self.stdout.write("Nothing to index.")
            return

        summary = f"Indexed {indexed} material(s)"
        if failed:
            summary += f", {failed} could not be read (see the log for why)"
        self.stdout.write(self.style.SUCCESS(summary))
