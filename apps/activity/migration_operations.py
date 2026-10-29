from django.db import migrations
from django.db.migrations.exceptions import IrreversibleError


class AddFieldIfMissing(migrations.AddField):
    """Add a field only when a database from the other branch lacks it."""

    reduces_to_sql = True
    reversible = False

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        field = model._meta.get_field(self.name)
        with schema_editor.connection.cursor() as cursor:
            columns = {
                column.name
                for column in schema_editor.connection.introspection.get_table_description(
                    cursor, model._meta.db_table
                )
            }
        if field.column not in columns:
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        raise IrreversibleError(
            "This compatibility migration will not remove a field that may predate it."
        )


class AddConstraintIfMissing(migrations.AddConstraint):
    """Add a named constraint only when a database from another branch lacks it."""

    reduces_to_sql = True
    reversible = False

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        with schema_editor.connection.cursor() as cursor:
            constraints = schema_editor.connection.introspection.get_constraints(
                cursor, model._meta.db_table
            )
        if self.constraint.name not in constraints:
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        raise IrreversibleError(
            "This compatibility migration will not remove a constraint that may predate it."
        )
