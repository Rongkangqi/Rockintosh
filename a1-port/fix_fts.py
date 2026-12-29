# SPDX-License-Identifier: GPL-2.0-only
"""Generate a new, board-specific SDK driver copy, never edit the supplied kernel."""
import argparse
from hashlib import sha256
from pathlib import Path

SDK = {
    'focaltech_core.c':'9ac26f632aef51845fca840fdcb061263b79e20cb863d6fec9cd3b837192b9e4',
    'focaltech_i2c.c':'8e96703879697f4eb52472563efd89b8d577cf6c533e01f1a1ee3b4b18338aa0',
    'focaltech_common.h':'4b1efe45e18c3afdea756a44cb44d05dd9ac02fed360edf5e4d7e6d1f23c7502',
    'focaltech_config.h':'b7ec8fe6984f24f9d990f58f321346592dbf56501ba4bda0f185398c179d055d',
    'focaltech_core.h':'c87d1ff1be1e83dd760ca7dee5156565c892c9a9335e083696e588364113c96d'
}

# Match the IDs in this exact SDK. No boot-mode or firmware commands.
IDENTIFY = '''
static int a1_fts_status = -EINPROGRESS;
module_param_named(detection, a1_fts_status, int, 0444);

static int fts_get_ic_information(struct fts_ts_data *ts_data)
{
    const struct ft_chip_t ids[] = FTS_CHIP_TYPE_MAPPING;
    struct i2c_client *client = ts_data->client;
    int attempt, ret = -ENODEV;
    unsigned int i;
    u8 hi, lo;

    ts_data->ic_info.is_incell = FTS_CHIP_IDC;
    ts_data->ic_info.hid_supported = FTS_HID_SUPPORTTED;
    fts_reset_proc(200);
    for (attempt = 0; attempt < 5; ++attempt) {
        if (attempt)
            msleep(100);
        ret = fts_i2c_read_reg(client, FTS_REG_CHIP_ID, &hi);
        if (ret < 0)
            continue;
        ret = fts_i2c_read_reg(client, FTS_REG_CHIP_ID2, &lo);
        if (ret < 0)
            continue;
        for (i = 0; i < ARRAY_SIZE(ids); ++i) {
            if (hi == ids[i].chip_idh && lo == ids[i].chip_idl) {
                ts_data->ic_info.ids = ids[i];
                return 0;
            }
        }
        ret = -ENODEV;
    }
    return ret;
}

'''
# In a threaded IRQF_ONESHOT handler, sleeping leaves this IRQ masked.
# Release once per outage. A subsequent valid frame immediately clears backoff.
RECOVER = '''
    if (ret < 0) {
        if (ts_data->a1_errors < 6) {
            ++ts_data->a1_errors;
            if (ts_data->a1_errors == 6) {
                fts_release_all_finger();
                ts_data->touchs = 0;
            }
        }
        msleep(ts_data->a1_errors < 6 ? 20 : 250);
    } else {
        ts_data->a1_errors = 0;
    }
'''


def once(text, old, new):
    if text.count(old)!=1:
        raise ValueError('unexpected source anchor')
    return text.replace(old,new)


def replace_range(text, start, stop, new, where=0):
    a = text.index(start,where)
    b = text.index(stop,a)
    return text[:a]+new+text[b:]


def generate(src, dst, module=False):
    files = {}
    for name,expected in SDK.items():
        path = src/name
        data = path.read_bytes()
        if path.is_symlink() or sha256(data).hexdigest()!=expected:
            raise ValueError('unrecognized SDK source: '+name)
        files[name] = data.decode()
    core = files['focaltech_core.c']
    core = replace_range(core,'static int fts_get_chip_types(', 'void fts_tp_state_recovery(',IDENTIFY)
    core = replace_range(core,'    static int i2c_error_count', '#if FTS_GESTURE_EN','')
    core = replace_range(core,'    if (ret < 0) {','    data->point_num = buf',
                         '    if (ret < 0)\n        return ret;\n',
                         core.index('ret = fts_i2c_read(data->client'))
    core = once(core,'    ret = fts_read_touchdata(ts_data);',
                '    ret = fts_read_touchdata(ts_data);'+RECOVER)
    core = replace_range(core,'    if (ts_data->irq != ts_data->client->irq)',
                         '    ret = request_threaded_irq', '''    if (ts_data->irq < 0)
        return ts_data->irq;
    if (ts_data->irq != ts_data->client->irq ||
        pdata->irq_gpio_flags != IRQF_TRIGGER_LOW)
        return -EINVAL;
''')
    core = once(core,'    input_mt_init_slots(input_dev, pdata->max_touch_number, INPUT_MT_DIRECT);',
                '''    ret = input_mt_init_slots(input_dev, pdata->max_touch_number, INPUT_MT_DIRECT);
    if (ret)
        goto err_point_buf;''')
    probe = core.index('static int fts_ts_probe(')
    core = replace_range(core,'    ret = fts_input_init(ts_data);','    ret = fts_gpio_configure(ts_data);','',probe)
    core = replace_range(core,'#if (!FTS_CHIP_IDC)','#if FTS_APK_NODE_EN','''    ret = fts_get_ic_information(ts_data);
    a1_fts_status = ret;
    if (ret) {
        dev_info(&client->dev, "A1: no supported touch controller (%d), no input or IRQ registered\\n", ret);
        goto err_a1_gpio;
    }
    ret = fts_input_init(ts_data);
    if (ret)
        goto err_a1_gpio;

''',probe)
    core = replace_range(core,'err_irq_req:','    if (ts_data->ts_workqueue)', '''err_irq_req:
    input_unregister_device(ts_data->input_dev);
    kfree_safe(ts_data->point_buf);
    kfree_safe(ts_data->events);
err_a1_gpio:
    gpio_free(pdata->reset_gpio);
    gpio_free(pdata->irq_gpio);
err_gpio_config:
    i2c_set_clientdata(client, NULL);
    fts_data = NULL;
''',probe)
    core = replace_range(core,'    if (fb_unregister_client(&ts_data->fb_notif))','#elif defined(CONFIG_HAS_EARLYSUSPEND)',
                         '    fb_unregister_client(&ts_data->fb_notif);\n')
    core = once(core,'    ret = fts_gpio_configure(ts_data);','''    if (!gpio_is_valid(pdata->reset_gpio) || !gpio_is_valid(pdata->irq_gpio)) {
        ret = -EINVAL;
        goto err_gpio_config;
    }
    ret = fts_gpio_configure(ts_data);''')
    core = once(core,'    if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C)) {',
                '''    if (client->addr != 0x38 || client->adapter->nr != 4 ||
        !of_device_is_compatible(client->dev.of_node, "focaltech,fts"))
        return -ENODEV;
    if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C)) {''')
    if module:
        core = once(core,'.name = FTS_DRIVER_NAME,','.name = "a1fts",')
    hdr = once(files['focaltech_core.h'],'struct fts_ts_data {',
               'struct fts_ts_data {\n    unsigned int a1_errors;')
    io = files['focaltech_i2c.c']
    for n in (1,2):
        line = f'ret = i2c_transfer(client->adapter, msgs, {n});'
        io = io.replace(line,line+f'\n                if (ret >= 0 && ret != {n})\n                    ret = -EIO;',1)
    files.update({'focaltech_core.c':core,'focaltech_core.h':hdr,'focaltech_i2c.c':io})
    dst.mkdir(mode=0o700,exist_ok=False)
    for name,text in files.items():
        (dst/name).write_bytes(text.encode())
    if module:
        (dst/'Makefile').write_text('obj-m := a1fts.o\na1fts-y := focaltech_core.o focaltech_i2c.o\n')
    else:
        (dst/'Makefile').write_text('obj-$(CONFIG_TOUCHSCREEN_FTS) += focaltech-ts.o\n'
                                    'focaltech-ts-y := focaltech_core.o focaltech_i2c.o\n')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('src', type=Path)
    p.add_argument('dst', type=Path)
    p.add_argument('--module',action='store_true')
    a = p.parse_args()
    generate(a.src,a.dst,a.module)
