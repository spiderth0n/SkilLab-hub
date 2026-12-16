# Filling PDF forms

1. List the fields first: `PdfReader(path).get_fields()`.
2. Match each field name to the label the user sees; ask if two fields look alike.
3. Write values with `PdfWriter.update_page_form_field_values`, then save to a new file.
4. Never overwrite the original form.
