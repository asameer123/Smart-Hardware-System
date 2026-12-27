"""Generate the machine-readable OpenAPI 3 schema to docs/openapi.yaml."""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from drf_spectacular.generators import SchemaGenerator


class Command(BaseCommand):
    help = 'Generate the OpenAPI 3 schema (docs/openapi.yaml) from the live URLconf.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--output',
            default=str(Path(settings.BASE_DIR).parent / 'docs' / 'openapi.yaml'),
            help='Destination file (default: <repo>/docs/openapi.yaml).',
        )

    def handle(self, *args, **options):
        generator = SchemaGenerator()
        schema = generator.get_schema(request=None, public=True)
        from drf_spectacular.renderers import OpenApiYamlRenderer

        content = OpenApiYamlRenderer().render(schema, renderer_context={})
        if isinstance(content, bytes):
            content = content.decode('utf-8')
        output = Path(options['output'])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding='utf-8')

        paths = schema.get('paths', {})
        operations = sum(
            len([m for m in item if m in ('get', 'post', 'put', 'patch', 'delete')])
            for item in paths.values()
        )
        self.stdout.write(self.style.SUCCESS(
            f'Wrote {output} ({len(paths)} paths, {operations} operations, '
            f'{len(schema.get("components", {}).get("schemas", {}))} schemas).'
        ))
