import { Alert, IconButton, InputAdornment, Stack, Typography } from '@mui/material';
import Visibility from '@mui/icons-material/Visibility';
import VisibilityOff from '@mui/icons-material/VisibilityOff';
import { useState } from 'react';
import * as yup from 'yup';
import { useLocation, useNavigate } from 'react-router-dom';
import { Form, Formik } from 'formik';
import HttpService from '../../components/httpService';
import Http from '../../components/httpService/Http';
import TextFieldWrapper from '../../components/formik/textfield';
import { dataForm } from '../../utils';
import { latinDigits } from 'utils/latinDigits';
import { saveToken } from 'utils/session';
import Button from 'components/button';
import { passwordError } from 'utils/passwordError';

const validationSchema = yup.object({
  username: yup.string().trim().required('Enter your username'),
  password: yup.string().required('Enter your password')
});

const Login = () => {
  const navigate = useNavigate();
  const { state } = useLocation();
  const [isLoading, setIsLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [formError, setFormError] = useState('');

  const handleSubmit = (values) => {
    setIsLoading(true);
    setFormError('');
    HttpService()
      .post(
        '/admin/token',
        dataForm({
          username: values.username.trim(),
          password: latinDigits(values.password),
          grant_type: 'password'
        }),
        { headers: { 'Content-Type': 'multipart/form-data' } }
      )
      .then((res) => {
        saveToken(res.data.access_token);
        // the page that was asked for; the root is nobody's request
        const asked = state?.from?.pathname !== '/' && state?.from;
        navigate(asked || '/start', { replace: true });
      })
      .catch((err) => {
        const status = err?.response?.status;
        if (status === 429 && passwordError(err)) {
          setFormError(passwordError(err));
        } else if (status === 400 || status === 401 || status === 404) {
          // Http.error reloads the page on 401, which would erase this message.
          setFormError('Incorrect username or password.');
        } else if (!err?.response) {
          setFormError('Cannot reach the server. Check your connection and try again.');
        } else {
          Http.error(err);
        }
      })
      .finally(() => setIsLoading(false));
  };

  return (
    <main className="login">
      <div className="login__panel fade-in">
        <img
          className="login__logo"
          src={`${process.env.PUBLIC_URL}/logo96.png`}
          alt="Elora VPN"
          width={72}
          height={72}
        />
        <div className="login__card">
          <Typography variant="h1" component="h1" className="login__title">
            Sign in
          </Typography>
          <Typography className="login__hint">Use your admin account to manage Elora.</Typography>
          <Formik
            initialValues={{ username: '', password: '' }}
            validationSchema={validationSchema}
            onSubmit={handleSubmit}
          >
            {() => (
              <Form noValidate>
                <Stack spacing={2.5}>
                  {formError && (
                    <Alert severity="error" role="alert" sx={{ fontSize: 14 }}>
                      {formError}
                    </Alert>
                  )}
                  <TextFieldWrapper
                    name="username"
                    label="Username"
                    autoFocus
                    autoComplete="username"
                    inputProps={{ autoCapitalize: 'none', spellCheck: false }}
                  />
                  <TextFieldWrapper
                    type={showPassword ? 'text' : 'password'}
                    name="password"
                    label="Password"
                    autoComplete="current-password"
                    InputProps={{
                      endAdornment: (
                        <InputAdornment position="end">
                          <IconButton
                            edge="end"
                            onClick={() => setShowPassword((s) => !s)}
                            aria-label={showPassword ? 'Hide password' : 'Show password'}
                            aria-pressed={showPassword}
                          >
                            {showPassword ? <VisibilityOff /> : <Visibility />}
                          </IconButton>
                        </InputAdornment>
                      )
                    }}
                  />
                  <Button
                    type="submit"
                    isLoading={isLoading}
                    fullWidth
                    size="large"
                    sx={{ margin: 0, padding: '12px 16px', fontSize: 15 }}
                  >
                    Sign in
                  </Button>
                </Stack>
              </Form>
            )}
          </Formik>
        </div>
      </div>
    </main>
  );
};

export default Login;
