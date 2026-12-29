// Linux desktop services are optional. Use a private main context for the
// request, so a missing portal cannot consume the app's input or worker events.
#include <gio/gio.h>
#include <stdint.h>
#include <string.h>

typedef struct { GMainLoop *loop; char *path; } Selection;

static void answer(GDBusConnection *bus, const gchar *sender, const gchar *path,
                   const gchar *iface, const gchar *signal, GVariant *params, gpointer data) {
    Selection *choice = data;
    GVariant *result = NULL;
    guint32 code;
    if (!g_variant_is_of_type(params, G_VARIANT_TYPE("(ua{sv})"))) return;
    g_variant_get(params, "(u@a{sv})", &code, &result);
    gchar **uris = NULL;
    if (!code && g_variant_lookup(result, "uris", "^as", &uris)) {
        if (uris[0] && !uris[1]) choice->path = g_filename_from_uri(uris[0], NULL, NULL);
        g_strfreev(uris);
    }
    g_variant_unref(result);
    g_main_loop_quit(choice->loop);
}

static gboolean timeout(gpointer data) {
    g_main_loop_quit(data);
    return G_SOURCE_REMOVE;
}

int32_t df_picker(char *out, size_t cap) {
    GDBusConnection *bus = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    if (!bus) return 0;
    GMainContext *ctx = g_main_context_new();
    g_main_context_push_thread_default(ctx);
    Selection choice = {g_main_loop_new(ctx, FALSE), NULL};
    char *token = g_strdup_printf("downfyn_%u", g_random_int());
    char *sender = g_strdup(g_dbus_connection_get_unique_name(bus) + 1);
    g_strdelimit(sender, ".", '_');
    char *path = g_strdup_printf("/org/freedesktop/portal/desktop/request/%s/%s", sender, token);
    guint id = g_dbus_connection_signal_subscribe(bus, "org.freedesktop.portal.Desktop",
        "org.freedesktop.portal.Request", "Response", path, NULL, G_DBUS_SIGNAL_FLAGS_NONE, answer, &choice, NULL);
    GVariantBuilder options;
    g_variant_builder_init(&options, G_VARIANT_TYPE_VARDICT);
    g_variant_builder_add(&options, "{sv}", "directory", g_variant_new_boolean(TRUE));
    g_variant_builder_add(&options, "{sv}", "handle_token", g_variant_new_string(token));
    GVariant *reply = g_dbus_connection_call_sync(bus, "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop", "org.freedesktop.portal.FileChooser", "OpenFile",
        g_variant_new("(ssa{sv})", "", "Choose folder", &options), G_VARIANT_TYPE("(o)"),
        G_DBUS_CALL_FLAGS_NONE, 3000, NULL, NULL);
    if (reply) {
        const char *handle;
        g_variant_get(reply, "(&o)", &handle);
        if (!strcmp(handle, path)) {
            GSource *timer = g_timeout_source_new_seconds(120);
            g_source_set_callback(timer, timeout, choice.loop, NULL);
            g_source_attach(timer, ctx);
            g_main_loop_run(choice.loop);
            g_source_destroy(timer);
            g_source_unref(timer);
        }
        g_variant_unref(reply);
    }
    g_dbus_connection_signal_unsubscribe(bus, id);
    g_main_loop_unref(choice.loop);
    g_main_context_pop_thread_default(ctx);
    g_main_context_unref(ctx);
    g_object_unref(bus);
    g_free(sender);
    g_free(token);
    g_free(path);
    int n = 0;
    if (choice.path && strlen(choice.path) < cap) {
        n = strlen(choice.path);
        memcpy(out, choice.path, n);
    }
    g_free(choice.path);
    return n;
}

int32_t df_reveal(const char *buf, size_t n) {
    GDBusConnection *bus = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    if (!bus) return 0;
    char *path = g_strndup(buf, n);
    char *uri = g_filename_to_uri(path, NULL, NULL);
    const char *uris[] = {uri, NULL};
    GVariant *reply = uri ? g_dbus_connection_call_sync(bus, "org.freedesktop.FileManager1",
        "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", "ShowItems",
        g_variant_new("(^ass)", uris, ""), NULL, G_DBUS_CALL_FLAGS_NONE, 3000, NULL, NULL) : NULL;
    g_free(uri);
    g_free(path);
    g_object_unref(bus);
    if (!reply) return 0;
    g_variant_unref(reply);
    return 1;
}
