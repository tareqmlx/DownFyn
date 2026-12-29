// Follow the host's application preference. Hosts without a preference
// keep the original dark theme.
#include <stdint.h>

#ifdef _WIN32
#include <windows.h>
int32_t df_light(void) {
    DWORD light, size = sizeof light;
    LSTATUS result = RegGetValueW(HKEY_CURRENT_USER,
        L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize",
        L"AppsUseLightTheme", RRF_RT_REG_DWORD, NULL, &light, &size);
    return result == ERROR_SUCCESS ? light != 0 : result == ERROR_FILE_NOT_FOUND;
}
#else
#include <gio/gio.h>
static gboolean light;
static void read_scheme(GSettings *settings, const char *key, gpointer data) {
    (void)data;
    gchar *scheme = g_settings_get_string(settings, key);
    light = !g_str_equal(scheme, "prefer-dark");
    g_free(scheme);
}

int32_t df_light(void) {
    static gboolean initialized;
    static GMainContext *context;
    if (!initialized) {
        initialized = TRUE;
        GSettingsSchemaSource *source = g_settings_schema_source_get_default();
        GSettingsSchema *schema = source ?
            g_settings_schema_source_lookup(source, "org.gnome.desktop.interface", TRUE) : NULL;
        if (schema && g_settings_schema_has_key(schema, "color-scheme")) {
            context = g_main_context_new();
            g_main_context_push_thread_default(context);
            GSettings *settings = g_settings_new_full(schema, NULL, NULL);
            g_main_context_pop_thread_default(context);
            g_signal_connect(settings, "changed::color-scheme", G_CALLBACK(read_scheme), NULL);
            read_scheme(settings, "color-scheme", NULL);
        }
        if (schema) g_settings_schema_unref(schema);
    }
    if (context) g_main_context_iteration(context, FALSE);
    return light;
}
#endif
