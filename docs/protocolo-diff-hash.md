# Protocolo Determinístico de `diff_sha256`

Este documento define o algoritmo canônico para cálculo e verificação independente do campo `diff_sha256` em envelopes Bilateral Ultra.

## 1. Parâmetros do Intervalo

- **Commit-base (`<base>`)**: SHA-1 completo (40 caracteres hexadecimais minúsculos) do commit anterior ao conjunto de mudanças avaliado.
- **Commit-alvo (`<commit>`)**: SHA-1 completo (40 caracteres hexadecimais minúsculos) do commit avaliado.
- **Intervalo**: `<base>..<commit>`.

## 2. Comando Git Exato

```bash
git -c core.quotepath=false diff --no-color --no-ext-diff --full-index --binary <base>..<commit>
```

### Opções Obrigatórias

- `-c core.quotepath=false`: evita escape octal de caminhos não-ASCII.
- `--no-color`: remove códigos ANSI.
- `--no-ext-diff`: ignora drivers externos de diff configurados localmente.
- `--full-index`: emite hashes completos de objetos no cabeçalho do diff.
- `--binary`: inclui representação determinística de arquivos binários.
- **Contexto**: padrão do Git (`-U3`).
- **Ordenação e seleção de paths**: ordenação lexicográfica padrão do Git sobre todos os arquivos alterados no intervalo `<base>..<commit>`.

## 3. Codificação e Cálculo de Hash

- **Bytes**: fluxo bruto (`stdout`) emitido pelo comando Git acima, sem normalização de quebras de linha.
- **Algoritmo**: SHA-256 em hexadecimal minúsculo (64 caracteres).
- **Comando de referência**:

```bash
git -c core.quotepath=false diff --no-color --no-ext-diff --full-index --binary <base>..<commit> | sha256sum
```

## 4. Verificação Independente

Utilize `scripts/verify_diff_hash.py`:

```bash
python3 scripts/verify_diff_hash.py <base> <commit> --expected <diff_sha256>
```
