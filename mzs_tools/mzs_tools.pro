SOURCES = mzs_tools.py \
          core/mzs_project_manager.py \
          core/project_structure.py \
          core/ms3_planning/html_report.py \
          core/ms3_planning/model.py \
          core/ms3_planning/planning.py \
          core/ms3_planning/project_layers.py \
          core/ms3_planning/reader.py \
          core/ms3_planning/writer.py \
          core/polygon_cleaner.py \
          core/survey_report/column_renderer.py \
          core/survey_report/html_writer.py \
          core/survey_report/report.py \
          core/survey_report/texts.py \
          gui/dlg_clean_polygons.py \
          gui/dlg_create_project.py \
          gui/dlg_export_data.py \
          gui/dlg_fix_layers.py \
          gui/dlg_import_data.py \
          gui/dlg_info.py \
          gui/dlg_load_ogc_services.py \
          gui/dlg_manage_attachments.py \
          gui/dlg_metadata_edit.py \
          gui/dlg_ms3_planning.py \
          gui/dlg_merge_projects.py \
          gui/dlg_settings.py \
          gui/dlg_survey_report.py \
          gui/dock_survey_dashboard.py \
          gui/dock_project_dashboard.py \
          gui/ms3_planning_figures.py \
          gui/project_dashboard/charts.py \
          gui/project_dashboard/checks.py \
          gui/project_dashboard/geometry_checks.py \
          gui/survey_dashboard/log_view.py \
          gui/survey_dashboard/record_editor.py \
          gui/survey_dashboard/repository.py \
          gui/survey_dashboard/schema.py \
          plugin_utils/dependency_manager.py \
          plugin_utils/misc.py \
          tasks/access_db_connection.py \
          tasks/attachments_task_manager.py \
          tasks/attachments_task.py \
          tasks/clean_polygons_task.py \
          tasks/export_project_files_task.py \
          tasks/export_siti_lineari_task.py \
          tasks/export_siti_puntuali_task.py \
          tasks/import_shapefile_task.py \
          tasks/import_siti_lineari_task.py \
          tasks/import_siti_puntuali_task.py \
          tasks/import_data_task_manager.py \
          tasks/export_data_task_manager.py \
          tasks/merge_projects_task.py \
          tasks/merge_projects_task_manager.py \
          tasks/ms3_planning_task.py \
          tasks/standard_project.py \
          processing/algorithms.py \
          processing/feedback_log.py \
          processing/project_update.py \
          processing/provider.py \
          processing/standard_project_import.py \
          processing/standard_project_export.py

FORMS = gui/dlg_clean_polygons.ui \
        gui/dlg_create_project.ui \
        gui/dlg_export_data.ui \
        gui/dlg_fix_layers.ui \
        gui/dlg_import_data.ui \
        gui/dlg_info.ui \
        gui/dlg_load_ogc_services.ui \
        gui/dlg_manage_attachments.ui \
        gui/dlg_metadata_edit.ui \
        gui/dlg_ms3_planning.ui \
        gui/dlg_merge_projects.ui \
        gui/dlg_settings.ui \
        gui/dlg_survey_report.ui \
        gui/dock_survey_dashboard.ui \
        gui/dock_project_dashboard.ui


TRANSLATIONS = i18n/MzSTools_it.ts
