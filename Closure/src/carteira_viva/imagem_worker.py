"""Decodifica imagem em processo sem credenciais; entrada/saída limitadas."""
import io
import sys
import warnings


def limitar_processo():
    memoria = 256 * 1024 * 1024
    if sys.platform != 'win32':
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (memoria, memoria))
        resource.setrlimit(resource.RLIMIT_CPU,(3,3))
        return None

    import win32api
    import win32job
    job = win32job.CreateJobObject(None, '')
    tipo = win32job.JobObjectExtendedLimitInformation
    limites = win32job.QueryInformationJobObject(job, tipo)
    basicos = limites['BasicLimitInformation']
    basicos['LimitFlags'] = win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY | win32job.JOB_OBJECT_LIMIT_PROCESS_TIME
    basicos['PerProcessUserTimeLimit'] = 3 * 10_000_000  # unidades de 100 ns
    limites['ProcessMemoryLimit'] = memoria
    win32job.SetInformationJobObject(job, tipo, limites)
    win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    return job


def main():
    try:
        _job = limitar_processo()  # manter o handle aberto durante a conversão
        from PIL import Image,ImageOps
        Image.MAX_IMAGE_PIXELS=4_000_000
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        dados=sys.stdin.buffer.read(1024*1024+1)
        if len(dados)>1024*1024: return 2
        with Image.open(io.BytesIO(dados)) as img:
            if img.format not in ('PNG','JPEG','WEBP') or getattr(img,'n_frames',1)!=1 or img.width*img.height>4_000_000:
                return 2
            img.load(); limpa=ImageOps.exif_transpose(img).convert('RGBA')
            limpa.thumbnail((1024,1024))
            saida=io.BytesIO(); limpa.save(saida,format='WEBP',quality=85,method=4)
        b=saida.getvalue()
        if len(b)>1024*1024: return 2
        sys.stdout.buffer.write(b)
        return 0
    except Exception:
        return 2


if __name__=='__main__': raise SystemExit(main())
